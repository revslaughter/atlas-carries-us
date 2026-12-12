// swift-tools-version:6.0
// A stand-in for the swift-argument-parser package: the names that the
// fixture's commands use, so the adapter's tests build without a network.
// The map leaves it out.
import PackageDescription

let package = Package(
  name: "ArgumentParser",
  products: [.library(name: "ArgumentParser", targets: ["ArgumentParser"])],
  targets: [.target(name: "ArgumentParser")],
  swiftLanguageModes: [.v5]
)
