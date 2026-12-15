"""Serialize reservations before any Modal app starts. Money stored in integer micro-USD."""

import fcntl
import json
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .sources import write

BASE = Path(__file__).parent / "MODAL_BUDGET_LEDGER"
LIMIT = 35_000_000
STOP = 32_000_000
PLANS = {
    "optics": 4_000_000,
    "vision": 10_000_000,
    "ocr": 16_000_000,
    "coast": 2_000_000,
}
PROFILE = "alejandrotreny100"


def clock():
    return datetime.now(timezone.utc).isoformat()


def balance(rows):
    actual = sum(x["actual"] or 0 for x in rows)
    pending = sum(x["ceiling"] for x in rows if x["actual"] is None)
    return actual, pending, LIMIT - actual - pending


def check(rows, group, ceiling, gpu=True, pilot=True):
    if group not in PLANS or type(ceiling) is not int or not 0 < ceiling <= LIMIT:
        raise ValueError("Invalid reservation")
    actual, pending, left = balance(rows)
    if gpu and actual + pending >= STOP:
        raise ValueError("GPU firewall")
    if pilot and ceiling >= 1_000_000:
        raise ValueError("Pilot ceiling must be under $1")
    if not pilot and not any(
        r["group"] == group and r["pilot"] and r["status"] == "success" for r in rows
    ):
        raise ValueError("No successful pilot")
    used = sum(
        r["ceiling"] if r["actual"] is None else r["actual"]
        for r in rows
        if r["group"] == group
    )
    if ceiling > left or used + ceiling > PLANS[group]:
        raise ValueError("Insufficient uncommitted budget")


def save(rows):
    spent, pending, left = balance(rows)
    write(
        BASE.with_suffix(".json"),
        dict(
            profile=PROFILE,
            unit="microUSD",
            limit=LIMIT,
            gpu_stop=STOP,
            allocations=PLANS,
            settled=spent,
            pending=pending,
            available=left,
            jobs=rows,
        ),
    )
    lines = [
        "# Registro de Modal",
        "",
        f"Perfil `{PROFILE}`. Límite $35. Bloqueo de nuevos trabajos GPU desde $32, incluidas reservas abiertas.",
        "",
        "Plan en USD para cuencas 4, visión 10, OCR 16, costa 2 y margen 3. Cada piloto reserva menos de $1.",
        "",
        "La reserva sigue descontada hasta conciliar el importe bruto del informe de facturación. Una raya significa pendiente.",
        "",
        f"Confirmado ${spent / 1e6:.6f} · reservado ${pending / 1e6:.6f} · disponible ${left / 1e6:.6f}",
        "",
        "| Trabajo | Equipo | s previstos | USD previstos | Máximo reservado | s transcurridos | USD reales | Estado | App |",
        "|---|---|---:|---:|---:|---:|---:|---|---|",
    ]
    for r in rows:
        actual = "—" if r["actual"] is None else f"{r['actual'] / 1e6:.6f}"
        lines.append(
            f"| {r['job']} | {r['hardware']} | {r['seconds']} | {r['forecast'] / 1e6:.6f} | {r['ceiling'] / 1e6:.6f} | {r.get('elapsed', '—')} | {actual} | {r['status']} | {r.get('app_id') or '—'} |"
        )
    tmp = BASE.with_suffix(".part")
    tmp.write_text("\n".join(lines) + "\n")
    tmp.replace(BASE.with_suffix(".md"))


@contextmanager
def ledger():
    Path("_local").mkdir(exist_ok=True)
    with Path("_local/modal.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = BASE.with_suffix(".json")
        rows = json.loads(path.read_text())["jobs"]
        yield rows
        save(rows)


def reserve(job, group, hardware, seconds, forecast, ceiling, pilot=True):
    with ledger() as rows:
        if any(r["job"] == job for r in rows) or not re.fullmatch("[a-z0-9-]+", job):
            raise ValueError("Invalid or reused job id")
        if not 0 < forecast <= ceiling or seconds <= 0:
            raise ValueError("Invalid estimate")
        check(rows, group, ceiling, hardware != "CPU", pilot)
        rows.append(
            dict(
                job=job,
                group=group,
                hardware=hardware,
                seconds=seconds,
                forecast=forecast,
                ceiling=ceiling,
                pilot=pilot,
                actual=None,
                started=clock(),
                status="reserved",
            )
        )


def finish(job, status, app_id):
    with ledger() as rows:
        r = next(x for x in rows if x["job"] == job)
        if r["status"] != "reserved" or status not in {"success", "failed"}:
            raise ValueError("Invalid lifecycle transition")
        end = clock()
        r.update(
            status=status,
            app_id=app_id,
            finished=end,
            elapsed=round(
                (
                    datetime.fromisoformat(end) - datetime.fromisoformat(r["started"])
                ).total_seconds(),
                2,
            ),
        )


def settle(job, micro_usd, evidence):
    with ledger() as rows:
        r = next(x for x in rows if x["job"] == job)
        if (
            r["status"] == "reserved"
            or r["actual"] is not None
            or type(micro_usd) is not int
            or micro_usd < 0
            or not evidence
        ):
            raise ValueError("Need final billing evidence")
        r.update(actual=micro_usd, evidence=evidence, settled_at=clock())


def reconcile():
    """Recheck all app ids. Never release a reservation from missing or partial running charges."""
    import subprocess
    from decimal import Decimal, ROUND_CEILING

    raw = subprocess.check_output(
        [
            "modal",
            "billing",
            "report",
            "--profile",
            PROFILE,
            "--start",
            "2026-12-12",
            "--resolution",
            "h",
            "--json",
        ],
        text=True,
    )
    latest = subprocess.check_output(
        [
            "modal",
            "billing",
            "report",
            "--profile",
            PROFILE,
            "--for",
            "today",
            "--resolution",
            "h",
            "--json",
        ],
        text=True,
    )
    date = clock()[:10]
    costs = [
        x for x in json.loads(raw) if x["interval_start"][:10] != date
    ] + json.loads(latest)
    with ledger() as rows:
        for r in rows:
            billed = [
                x
                for x in costs
                if x.get("object_id") == r.get("app_id")
                and x.get("description") == "pharos-" + r["job"]
            ]
            if not billed or not r.get("app_id"):
                continue
            value = sum(Decimal(x["cost"]) for x in billed)
            if value < 0:
                raise ValueError("Credits require a gross-cost report")
            r.update(observed_usd=str(value), observed_at=clock(), evidence=billed)
            if (
                r["status"] != "reserved"
                and (
                    datetime.now(timezone.utc) - datetime.fromisoformat(r["finished"])
                ).total_seconds()
                > 120
            ):
                r["actual"] = int(
                    (value * 1_000_000).to_integral_value(rounding=ROUND_CEILING)
                )
        print("Settled, reserved, available (micro-USD)", balance(rows))


if __name__ == "__main__":
    reconcile()
