// The lendctl command: lends and returns books from a shell.

using Lending.Domain;
using Lending.Store;

namespace Lending.Cli;

/// <summary>Runs lendctl.</summary>
internal static class Program
{
    /// <summary>Reads the command line and runs one command.</summary>
    /// <param name="args">The command and its arguments.</param>
    /// <returns>The exit code: 0 when the command worked.</returns>
    private static int Main(string[] args)
    {
        var library = new Library(MemoryStore.Empty(), TimeProvider.System);
        return args.FirstOrDefault() switch
        {
            "borrow" => Commands.Borrow(library, args[1..]),
            _ => Commands.Usage(),
        };
    }
}

/// <summary>Holds one method per command of lendctl.</summary>
internal static class Commands
{
    /// <summary>Lends a book: <c>lendctl borrow BOOK MEMBER</c>.</summary>
    /// <param name="library">The library.</param>
    /// <param name="args">The book's and the member's numbers.</param>
    public static int Borrow(Library library, string[] args)
    {
        var loan = library.Borrow(new BookId(int.Parse(args[0])), new MemberId(int.Parse(args[1])));
        Console.WriteLine(loan.Due);
        return 0;
    }

    /// <summary>Prints how to call lendctl.</summary>
    public static int Usage()
    {
        Console.Error.WriteLine("usage: lendctl borrow BOOK MEMBER");
        return 2;
    }
}
