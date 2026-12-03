import AppKit
let dest = URL(fileURLWithPath: CommandLine.arguments[1])
for (v, label, rgb) in [("female","Voix féminine",[0.83,0.75,1.0]),("male","Voix masculine",[0.61,0.89,0.80])] {
 let im=NSImage(size:NSSize(width:1600,height:1600)); im.lockFocus()
 NSColor(calibratedRed:rgb[0],green:rgb[1],blue:rgb[2],alpha:1).setFill(); NSBezierPath(rect:NSRect(x:0,y:0,width:1600,height:1600)).fill()
 func draw(_ s:String,_ x:Int,_ y:Int,_ n:CGFloat,_ weight:NSFont.Weight){(s as NSString).draw(at:NSPoint(x:x,y:y),withAttributes:[.font:NSFont.systemFont(ofSize:n,weight:weight),.foregroundColor:NSColor(calibratedWhite:0.09,alpha:1)])}
 draw("Sapp0",90,1370,78,.bold); draw("333",64,600,460,.heavy); draw("Rhizomes",76,432,192,.heavy); draw("Essais en français",90,214,76,.medium); draw(label,90,115,69,.regular)
 im.unlockFocus(); let bit=NSBitmapImageRep(data: im.tiffRepresentation!)!;try bit.representation(using:.jpeg,properties:[.compressionFactor:0.91])!.write(to:dest.appendingPathComponent(v+".jpg"))
}
