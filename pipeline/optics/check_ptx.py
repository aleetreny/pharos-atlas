"""Offline CUDA device compilation smoke test. Does not use a GPU or NVRTC."""

import os
import subprocess

from .dem import OUT, sha256
from .engine import SOURCE


def main():
    import llvmlite.binding as llvm

    folder = OUT / "build"
    folder.mkdir(exist_ok=True, parents=True)
    path = folder / "radial.ll"
    # The host has Clang's CUDA intrinsics, but no CUDA SDK. Bind the three
    # math primitives directly to Clang builtins for this compilation only.
    subprocess.run(
        [
            "clang++",
            "-x",
            "cuda",
            "--cuda-device-only",
            "--cuda-gpu-arch=sm_80",
            "-nocudainc",
            "-nocudalib",
            "-D__CUDACC__",
            "-D__global__=__attribute__((global))",
            "-include",
            "__clang_cuda_builtin_vars.h",
            "-Dsqrt=__builtin_sqrt",
            "-Dfloor=__builtin_floor",
            "-Disfinite=__builtin_isfinite",
            "-S",
            "-emit-llvm",
            "-O3",
            "-ffp-contract=off",
            str(SOURCE),
            "-o",
            str(path),
        ],
        check=True,
        env={**os.environ, "TMPDIR": str(folder.resolve())},
    )
    llvm.initialize_all_targets()
    llvm.initialize_all_asmprinters()
    module = llvm.parse_assembly(path.read_text())
    module.verify()
    target = llvm.Target.from_triple("nvptx64-nvidia-cuda")
    machine = target.create_target_machine(cpu="sm_80")
    ptx = machine.emit_assembly(module)
    if not all(token in ptx for token in [".entry radial(", "%tid.x", "%ctaid.x", ".target sm_80"]):
        raise RuntimeError("Missing entry point or CUDA thread addressing")
    output = path.with_suffix(".ptx")
    output.write_text(ptx)
    print(output, sha256(output))


if __name__ == "__main__":
    main()
