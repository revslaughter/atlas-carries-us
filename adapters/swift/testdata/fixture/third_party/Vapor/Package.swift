// swift-tools-version:6.0
// A stand-in for the Vapor package: the few names that the fixture's routes
// use, so the adapter's tests build without a network. The map leaves it out.
import PackageDescription

let package = Package(
  name: "Vapor",
  products: [.library(name: "Vapor", targets: ["Vapor"])],
  targets: [.target(name: "Vapor")],
  swiftLanguageModes: [.v5]
)
