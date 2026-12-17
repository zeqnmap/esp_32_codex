import AppKit
import CoreAudio
import CoreGraphics
import Foundation
import IOKit

var sleeping = false
var wakeCount = 0
let notifications = NSWorkspace.shared.notificationCenter
let willSleep = notifications.addObserver(
    forName: NSWorkspace.willSleepNotification, object: nil, queue: .main
) { _ in sleeping = true }
let didWake = notifications.addObserver(
    forName: NSWorkspace.didWakeNotification, object: nil, queue: .main
) { _ in sleeping = false; wakeCount += 1 }

func idleSeconds() -> Int? {
    guard let match = IOServiceMatching("IOHIDSystem") else { return nil }
    let service = IOServiceGetMatchingService(kIOMainPortDefault, match)
    guard service != 0 else { return nil }
    defer { IOObjectRelease(service) }
    guard let value = IORegistryEntryCreateCFProperty(
        service, "HIDIdleTime" as CFString, kCFAllocatorDefault, 0
    )?.takeRetainedValue() as? NSNumber else { return nil }
    return Int(value.uint64Value / 1_000_000_000)
}

let audioApps = ["com.apple.Music", "com.spotify.client", "org.videolan.vlc",
                 "com.colliderli.iina", "com.apple.podcasts", "com.apple.TV",
                 "com.apple.quicktimeplayerx", "com.apple.Safari.WebApp.com.youtube.music"]

func property(_ selector: AudioObjectPropertySelector) -> AudioObjectPropertyAddress {
    AudioObjectPropertyAddress(
        mSelector: selector, mScope: kAudioObjectPropertyScopeGlobal,
        mElement: kAudioObjectPropertyElementMain
    )
}

func musicPlaying() -> Bool? {
    guard #available(macOS 14.2, *) else { return nil }
    let system = AudioObjectID(kAudioObjectSystemObject)
    var list = property(kAudioHardwarePropertyProcessObjectList)
    var bytes: UInt32 = 0
    guard AudioObjectGetPropertyDataSize(system, &list, 0, nil, &bytes) == noErr else { return nil }
    let count = Int(bytes) / MemoryLayout<AudioObjectID>.size
    if count == 0 { return false }
    var objects = [AudioObjectID](repeating: 0, count: count)
    let result = objects.withUnsafeMutableBufferPointer {
        AudioObjectGetPropertyData(system, &list, 0, nil, &bytes, $0.baseAddress!)
    }
    guard result == noErr else { return nil }
    for object in objects where object != 0 {
        var running: UInt32 = 0
        var size = UInt32(MemoryLayout<UInt32>.size)
        var runningAddress = property(kAudioProcessPropertyIsRunningOutput)
        guard AudioObjectGetPropertyData(object, &runningAddress, 0, nil, &size, &running) == noErr,
              running != 0 else { continue }
        var name: Unmanaged<CFString>?
        size = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
        var nameAddress = property(kAudioProcessPropertyBundleID)
        guard AudioObjectGetPropertyData(object, &nameAddress, 0, nil, &size, &name) == noErr,
              let name else { continue }
        let bundle = name.takeRetainedValue() as String
        if audioApps.contains(where: { bundle == $0 || bundle.hasPrefix($0 + ".") }) { return true }
    }
    return false
}

func report() {
    let session = CGSessionCopyCurrentDictionary() as? [String: Any]
    let locked = session.map {
        ($0["CGSSessionScreenIsLocked"] as? Bool ?? false) ||
        ($0["kCGSSessionOnConsoleKey"] as? Bool == false)
    }
    let app = NSWorkspace.shared.frontmostApplication?.localizedName.map { String($0.prefix(65)) }
    let hour = Calendar.current.component(.hour, from: Date())
    let values: [String: Any] = [
        "idleSeconds": idleSeconds().map { $0 as Any } ?? NSNull(),
        "activeApp": app.map { $0 as Any } ?? NSNull(),
        "locked": locked.map { $0 as Any } ?? NSNull(),
        "sleeping": sleeping,
        "wakeCount": wakeCount,
        "music": musicPlaying().map { $0 as Any } ?? NSNull(),
        "night": hour >= 23 || hour < 7
    ]
    if let data = try? JSONSerialization.data(withJSONObject: values),
       let line = String(data: data, encoding: .utf8) {
        print(line)
        fflush(stdout)
    }
}

report()
let timer = Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { _ in report() }
RunLoop.main.run()
