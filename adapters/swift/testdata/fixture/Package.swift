// swift-tools-version:6.0
// The Swift adapter's test fixture: an invented lending library. LendingCore
// holds the rules, lendd serves them over HTTP with Vapor, lendctl runs them
// from a shell with ArgumentParser, and LendingCoreTests tests them with
// XCTest and Swift Testing. The two packages in third_party stand in for
// Vapor and swift-argument-parser, so the tests need no network.
import PackageDescription

let package = Package(
  name: "lending",
  products: [
    .library(name: "LendingCore", targets: ["LendingCore"]),
    .executable(name: "lendd", targets: ["lendd"]),
    .executable(name: "lendctl", targets: ["lendctl"]),
  ],
  dependencies: [
    .package(path: "third_party/Vapor"),
    .package(path: "third_party/ArgumentParser"),
  ],
  targets: [
    .target(name: "LendingCore"),
    .executableTarget(
      name: "lendd",
      dependencies: ["LendingCore", .product(name: "Vapor", package: "Vapor")]),
    .executableTarget(
      name: "lendctl",
      dependencies: ["LendingCore", .product(name: "ArgumentParser", package: "ArgumentParser")]),
    .testTarget(name: "LendingCoreTests", dependencies: ["LendingCore"]),
  ],
  swiftLanguageModes: [.v5]
)
