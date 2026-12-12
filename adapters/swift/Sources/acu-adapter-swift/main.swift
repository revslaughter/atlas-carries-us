// The acu-adapter-swift program: it runs the Swift adapter and exits with its code.

import AcuSwift
import Foundation

exit(runAdapter(arguments: Array(CommandLine.arguments.dropFirst())))
