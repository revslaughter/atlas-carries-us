// A stand-in for swift-argument-parser, with its names and shapes. It parses
// nothing; the fixture only needs it to compile.

/// Describes a command: its name, its help and its subcommands.
public struct CommandConfiguration {
  /// The command's name on the command line.
  public var commandName: String?
  /// One line of help.
  public var abstract: String
  /// The commands below this one.
  public var subcommands: [ParsableCommand.Type]

  /// Makes a configuration.
  public init(commandName: String? = nil, abstract: String = "", subcommands: [ParsableCommand.Type] = []) {
    self.commandName = commandName
    self.abstract = abstract
    self.subcommands = subcommands
  }
}

/// A command that the parser can build from the command line.
public protocol ParsableCommand {
  /// The command's configuration.
  static var configuration: CommandConfiguration { get }
  /// Makes a command with default values.
  init()
  /// Runs the command.
  mutating func run() throws
}

extension ParsableCommand {
  /// The default configuration: no name, no subcommands.
  public static var configuration: CommandConfiguration { CommandConfiguration() }

  /// Does nothing; a command group needs no run.
  public mutating func run() throws {}

  /// Parses the process's arguments and runs the command.
  public static func main() {
    var command = Self()
    try? command.run()
  }
}

/// Marks a property as an option, such as `--limit 3`.
@propertyWrapper
public struct Option<Value> {
  /// The option's value.
  public var wrappedValue: Value

  /// Makes an option with a default value.
  public init(wrappedValue: Value) { self.wrappedValue = wrappedValue }
}

/// Marks a property as a positional argument.
@propertyWrapper
public struct Argument<Value> {
  /// The argument's value.
  public var wrappedValue: Value

  /// Makes an argument with a default value.
  public init(wrappedValue: Value) { self.wrappedValue = wrappedValue }
}
