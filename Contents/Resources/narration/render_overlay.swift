import Foundation
import AppKit
import CoreGraphics

func fail(_ code: String) -> Never { fputs(code + "\n", stderr); exit(2) }
guard CommandLine.arguments.count == 3 else { fail("USAGE spec.json output.png") }
let input = URL(fileURLWithPath: CommandLine.arguments[1])
let output = URL(fileURLWithPath: CommandLine.arguments[2])
guard !FileManager.default.fileExists(atPath: output.path) else { fail("OUTPUT_EXISTS") }
guard let data = try? Data(contentsOf: input), data.count < 1048576,
      let object = try? JSONSerialization.jsonObject(with: data),
      let spec = object as? [String: Any], let blocks = spec["blocks"] as? [[String: Any]] else { fail("BAD_SPEC") }
let width = 1920, height = 1080
guard let context = CGContext(data: nil, width: width, height: height, bitsPerComponent: 8,
 bytesPerRow: width * 4, space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue) else { fail("CONTEXT") }
context.clear(CGRect(x: 0, y: 0, width: width, height: height))
NSGraphicsContext.saveGraphicsState()
NSGraphicsContext.current = NSGraphicsContext(cgContext: context, flipped: false)
var measurements: [[String: Any]] = []
for block in blocks {
    guard let text = block["text"] as? String, text.count <= 12000,
          let x = block["x"] as? Double, let y = block["y"] as? Double,
          let w = block["width"] as? Double, let h = block["height"] as? Double,
          let requested = block["font_size"] as? Double, w > 0, h > 0,
          x >= 0, y >= 0, x + w <= 1920, y + h <= 1080 else { fail("BAD_BLOCK") }
    let rect = NSRect(x: x, y: 1080-y-h, width: w, height: h)
    NSColor(calibratedWhite: 0, alpha: 0.84).setFill(); rect.fill()
    let paragraph = NSMutableParagraphStyle(); paragraph.alignment = .center
    paragraph.lineBreakMode = .byWordWrapping; paragraph.lineSpacing = 4
    var size = requested
    var attributed: NSAttributedString? = nil
    var measured = NSRect.zero
    while size >= 18 {
        guard let font = NSFont(name: "Arial Unicode MS", size: size) else { fail("FONT_UNAVAILABLE") }
        let value = NSAttributedString(string: text, attributes: [.font: font, .foregroundColor: NSColor.white, .paragraphStyle: paragraph])
        let measuredCandidate = value.boundingRect(with: NSSize(width: w-24, height: 10000), options: [.usesLineFragmentOrigin, .usesFontLeading])
        if measuredCandidate.height <= h-16 { attributed = value; measured = measuredCandidate; break }
        size -= 1
    }
    guard let value = attributed else { fail("TEXT_DOES_NOT_FIT") }
    let draw = NSRect(x: rect.minX+12, y: rect.minY+(h-measured.height)/2, width: w-24, height: measured.height+2)
    value.draw(with: draw, options: [.usesLineFragmentOrigin, .usesFontLeading])
    measurements.append(["font_size": size, "text_characters": text.count, "height": measured.height])
}
NSGraphicsContext.restoreGraphicsState()
guard let cg = context.makeImage() else { fail("IMAGE") }
let bitmap = NSBitmapImageRep(cgImage: cg)
guard let png = bitmap.representation(using: .png, properties: [:]) else { fail("PNG") }
do { try png.write(to: output, options: .withoutOverwriting) } catch { fail("WRITE_FAILED") }
let result: [String: Any] = ["width": width, "height": height, "blocks": measurements, "font": "Arial Unicode MS"]
if let out = try? JSONSerialization.data(withJSONObject: result, options: [.sortedKeys]), let text = String(data: out, encoding: .utf8) { print(text) }
