// swift-tools-version:6.0
// The Swift adapter for Atlas Carries Us. It builds a Swift package once,
// reads the compiler's symbol graphs and index store, and writes the data
// format. It depends on no other package: CIndexStore loads the toolchain's
// libIndexStore at run time, and Foundation does the rest.
import PackageDescription

let package = Package(
  name: "acu-adapter-swift",
  products: [
    .executable(name: "acu-adapter-swift", targets: ["acu-adapter-swift"])
  ],
  targets: [
    .target(
      name: "CIndexStore",
      linkerSettings: [.linkedLibrary("dl", .when(platforms: [.linux]))]),
    .target(name: "AcuSwift", dependencies: ["CIndexStore"]),
    .executableTarget(name: "acu-adapter-swift", dependencies: ["AcuSwift"]),
    .testTarget(name: "AcuSwiftTests", dependencies: ["AcuSwift"]),
  ],
  swiftLanguageModes: [.v5]
)
