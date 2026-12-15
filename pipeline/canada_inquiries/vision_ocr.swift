import Foundation
import Vision
import AppKit

struct WordBox: Codable {
    let text: String
    let x0: Double
    let y0: Double
    let x1: Double
    let y1: Double
}

struct LineBox: Codable {
    let text: String
    let confidence: Float
    let x0: Double
    let y0: Double
    let x1: Double
    let y1: Double
    let words: [WordBox]
}

struct PageOCR: Codable {
    let image_path: String
    let width: Int
    let height: Int
    let uses_language_correction: Bool
    let recognition_level: String
    let lines: [LineBox]
}

func loadCGImage(at path: String) -> (CGImage, Int, Int)? {
    guard let url = URL(fileURLWithPath: path) as CFURL?,
          let src = CGImageSourceCreateWithURL(url, nil),
          let img = CGImageSourceCreateImageAtIndex(src, 0, nil) else {
        return nil
    }
    return (img, img.width, img.height)
}

func toTopLeft(_ r: CGRect) -> (Double, Double, Double, Double) {
    let x0 = Double(r.origin.x)
    let x1 = Double(r.origin.x + r.size.width)
    let y0 = Double(1.0 - (r.origin.y + r.size.height))
    let y1 = Double(1.0 - r.origin.y)
    return (x0, y0, x1, y1)
}

func recognizePage(path: String, useLangCorr: Bool) throws -> PageOCR {
    guard let (cgImage, w, h) = loadCGImage(at: path) else {
        throw NSError(domain: "vision_ocr", code: 1, userInfo: [NSLocalizedDescriptionKey: "Failed to load image: \(path)"])
    }
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["en-US"]
    request.automaticallyDetectsLanguage = false
    request.usesLanguageCorrection = useLangCorr
    request.minimumTextHeight = 0.002
    request.customWords = [
        "Jan.", "Feb.", "Mar.", "Apr.", "April", "May", "June", "July",
        "Aug.", "Sept.", "Oct.", "Nov.", "Dec.", "March",
        "Schr.", "Schooner", "Bgte.", "Bqte.", "Bqe.", "Str.", "Steamer",
        "Stranded", "Stranding", "Grounded", "Grounding", "Collided", "Collision",
        "Foundered", "Foundering", "Burnt", "Abandoned", "Capsized", "Ashore",
        "Wrecked", "Total", "Part.", "Partial", "Trifling", "Slight", "No damage", "No loss",
        "Lunenburg", "Parrsboro", "Yarmouth", "Shelburne", "Annapolis", "Halifax",
        "Sydney", "Louisburg", "Charlottetown", "Miramichi", "Pictou", "Weymouth",
        "Digby", "Canso", "Sable", "Anticosti", "Miquelon", "Chebucto", "Scatarie",
        "Restigouche", "St. Lawrence", "Montreal", "Quebec", "Sorel", "Kingston",
        "Collingwood", "Goderich", "Midland", "Sarnia", "Port Colborne", "Port Arthur",
        "Fort William", "Victoria", "Vancouver", "Nanaimo", "Esquimalt",
        "N.S.", "N.B.", "P.E.I.", "P.Q.", "Que.", "Ont.", "B.C.", "C.B.", "Nfld.", "Nfl'd.", "G.B.", "U.S.A.", "Bdos.", "Bbdoes.",
        "SS.", "S.S.", "C.G.S.", "Mast.", "Mt.", "Capt.", "Prel.", "Dept.", "Off. No.", "Lat.", "Lon.", "Long.", "Lg."
    ]

    let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
    try handler.perform([request])

    var lineBoxes: [LineBox] = []
    let observations = request.results ?? []
    for obs in observations {
        guard let cand = obs.topCandidates(1).first else { continue }
        let str = cand.string
        let (lx0, ly0, lx1, ly1) = toTopLeft(obs.boundingBox)
        var words: [WordBox] = []
        var idx = str.startIndex
        while idx < str.endIndex {
            while idx < str.endIndex && str[idx].isWhitespace {
                idx = str.index(after: idx)
            }
            if idx >= str.endIndex { break }
            var end = idx
            while end < str.endIndex && !str[end].isWhitespace {
                end = str.index(after: end)
            }
            let tok = String(str[idx..<end])
            let range = idx..<end
            if let rectObs = try? cand.boundingBox(for: range) {
                let (wx0, wy0, wx1, wy1) = toTopLeft(rectObs.boundingBox)
                words.append(WordBox(text: tok, x0: wx0, y0: wy0, x1: wx1, y1: wy1))
            } else {
                words.append(WordBox(text: tok, x0: lx0, y0: ly0, x1: lx1, y1: ly1))
            }
            idx = end
        }
        lineBoxes.append(LineBox(
            text: str,
            confidence: cand.confidence,
            x0: lx0, y0: ly0, x1: lx1, y1: ly1,
            words: words
        ))
    }
    // Sort top-to-bottom then left-to-right
    lineBoxes.sort {
        if abs($0.y0 - $1.y0) > 0.003 { return $0.y0 < $1.y0 }
        return $0.x0 < $1.x0
    }
    return PageOCR(
        image_path: path,
        width: w,
        height: h,
        uses_language_correction: useLangCorr,
        recognition_level: "accurate",
        lines: lineBoxes
    )
}

var args = Array(CommandLine.arguments.dropFirst())
var useLangCorr = false
var outDir: String? = nil
var inputs: [String] = []
var i = 0
while i < args.count {
    if args[i] == "--lang-corr" {
        useLangCorr = true
        i += 1
    } else if args[i] == "--out-dir" && i + 1 < args.count {
        outDir = args[i + 1]
        i += 2
    } else {
        inputs.append(args[i])
        i += 1
    }
}

if inputs.isEmpty {
    fputs("Usage: vision_ocr [--lang-corr] [--out-dir DIR] img1.png [img2.png ...]\n", stderr)
    exit(2)
}

let encoder = JSONEncoder()
encoder.outputFormatting = [.withoutEscapingSlashes]
let fm = FileManager.default
if let od = outDir {
    try? fm.createDirectory(atPath: od, withIntermediateDirectories: true)
}

var ok = 0
for inp in inputs {
    do {
        if let od = outDir {
            let base = URL(fileURLWithPath: inp).deletingPathExtension().lastPathComponent
            let outPath = URL(fileURLWithPath: od).appendingPathComponent("\(base).json")
            if fm.fileExists(atPath: outPath.path) {
                ok += 1
                continue
            }
            let res = try recognizePage(path: inp, useLangCorr: useLangCorr)
            let data = try encoder.encode(res)
            try data.write(to: outPath, options: .atomic)
        } else {
            let res = try recognizePage(path: inp, useLangCorr: useLangCorr)
            let data = try encoder.encode(res)
            FileHandle.standardOutput.write(data)
            FileHandle.standardOutput.write(Data("\n".utf8))
        }
        ok += 1
    } catch {
        fputs("ERROR \(inp): \(error)\n", stderr)
    }
}
fputs("DONE \(ok)/\(inputs.count)\n", stderr)
