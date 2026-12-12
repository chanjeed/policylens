import AppKit
import Foundation
import PDFKit
import Vision

struct Packet: Decodable {
    let packetId: String
    let specialty: String
    let pageCount: Int

    enum CodingKeys: String, CodingKey {
        case packetId = "packet_id"
        case specialty
        case pageCount = "page_count"
    }
}

struct VerificationError: LocalizedError {
    let message: String

    var errorDescription: String? { message }
}

func normalized(_ text: String) -> String {
    let folded = text.folding(
        options: [.caseInsensitive, .diacriticInsensitive],
        locale: Locale(identifier: "en_US_POSIX")
    )
    return String(String.UnicodeScalarView(
        folded.unicodeScalars.filter { CharacterSet.alphanumerics.contains($0) }
    ))
}

func recognize(_ page: PDFPage) throws -> String {
    try autoreleasepool {
        let image = page.thumbnail(of: NSSize(width: 1700, height: 2200), for: .mediaBox)
        guard let bitmap = image.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
            throw VerificationError(message: "could not render page")
        }
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.recognitionLanguages = ["en-US"]
        request.usesLanguageCorrection = false
        do {
            try VNImageRequestHandler(cgImage: bitmap).perform([request])
        } catch {
            throw VerificationError(message: "Vision text recognition failed")
        }
        let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }
        return normalized(lines.joined(separator: " "))
    }
}

func checkPacket(_ packet: Packet, in directory: URL) throws {
    let url = directory.appendingPathComponent(packet.packetId + ".pdf")
    guard let pdf = PDFDocument(url: url), pdf.pageCount == packet.pageCount,
          let cover = pdf.page(at: 0), let notes = pdf.page(at: 1) else {
        throw VerificationError(message: "could not read PDF or page count differs from manifest")
    }
    let coverText = try recognize(cover)
    for (label, value) in [
        ("cover heading", "Fax Packet"),
        ("packet ID", packet.packetId),
        ("specialty", packet.specialty),
    ] where !coverText.contains(normalized(value)) {
        throw VerificationError(message: "OCR did not recognize " + label)
    }
    let noteText = try recognize(notes)
    guard noteText.contains(normalized("Clinical Notes")) else {
        throw VerificationError(message: "OCR did not recognize the clinical notes heading")
    }
}

func verify(_ directory: URL) throws {
    let manifest = try String(
        contentsOf: directory.appendingPathComponent("manifest.jsonl"),
        encoding: .utf8
    )
    let decoder = JSONDecoder()
    var packets: [Packet] = []
    var ids: Set<String> = []
    for (index, line) in manifest.components(separatedBy: .newlines).enumerated()
        where !line.trimmingCharacters(in: .whitespaces).isEmpty {
        guard let packet = try? decoder.decode(Packet.self, from: Data(line.utf8)),
              packet.packetId.range(of: #"^FAX-[0-9]{4,}$"#, options: .regularExpression) != nil,
              !normalized(packet.specialty).isEmpty, packet.pageCount >= 2,
              ids.insert(packet.packetId).inserted else {
            throw VerificationError(message: "invalid or duplicate manifest record at line \(index + 1)")
        }
        packets.append(packet)
    }
    guard !packets.isEmpty else {
        throw VerificationError(message: "manifest has no records")
    }
    let actual = Set(try FileManager.default.contentsOfDirectory(atPath: directory.path)
        .filter { $0.lowercased().hasSuffix(".pdf") })
    guard actual == Set(ids.map { $0 + ".pdf" }) else {
        throw VerificationError(message: "PDF filenames do not match the manifest")
    }

    var failures = 0
    for packet in packets {
        do {
            try checkPacket(packet, in: directory)
        } catch {
            failures += 1
            fputs("\(packet.packetId) \(error.localizedDescription)\n", stderr)
        }
    }
    guard failures == 0 else {
        throw VerificationError(message: "\(failures) of \(packets.count) packets failed Vision OCR")
    }
    print("Vision OCR verified \(packets.count) fax packets")
}

do {
    guard CommandLine.arguments.count == 2 else {
        throw VerificationError(message: "Usage: swift verify_ocr.swift PILOT_DIRECTORY")
    }
    try verify(URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true))
} catch {
    fputs("\(error.localizedDescription)\n", stderr)
    exit(EXIT_FAILURE)
}
