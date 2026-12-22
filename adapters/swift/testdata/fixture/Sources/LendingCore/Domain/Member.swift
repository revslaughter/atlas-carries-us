// The people who borrow books, and the staff who run the library.

/// Holds one member of the library.
open class Member {
  /// The member's name.
  public let name: String
  /// The member's loans.
  public internal(set) var loans: [Loan] = []
  /// The member's mentor, if any.
  public weak var mentor: Member?
  /// The member's card number, made on first use.
  public lazy var card: String = makeCard()

  /// Makes a member.
  public required init(name: String) {
    self.name = name
  }

  /// Makes a guest member.
  public convenience init() {
    self.init(name: "guest")
  }

  /// Ends the membership.
  deinit {}

  /// Says how many books the member may still borrow.
  open func allowance() -> Int {
    maxLoans - loans.count
  }

  /// Makes a card number from the name.
  private func makeCard() -> String {
    "card-" + name
  }
}

/// Holds one member of the staff, who may borrow more.
public final class Staff: Member {
  /// Says how many books the staff member may still borrow.
  public override func allowance() -> Int {
    super.allowance() + 2
  }

  /// Makes a staff member.
  public required init(name: String) {
    super.init(name: name)
  }
}

/// Keeps the loans of every member in one place, safe across tasks.
public actor Ledger {
  /// The loans, by member.
  private var byMember: [String: [Loan]] = [:]

  /// Makes an empty ledger.
  public init() {}

  /// Records one loan.
  public func record(_ loan: Loan) {
    byMember[loan.member, default: []].append(loan)
  }

  /// Returns the loans of one member.
  public func loans(of member: String) -> [Loan] {
    byMember[member] ?? []
  }

  /// Returns the ledger's name, which needs no isolation.
  public nonisolated func label() -> String { "ledger" }
}
