// Holds one symbol of the map while the adapter builds it: its declaration,
// its place in the tree, and the fields that the document gets.

package acu.adapter.kotlin

import org.jetbrains.kotlin.psi.KtElement

/**
 * One symbol of the map.
 *
 * @property decl the declaration: a class, object, function, property,
 *   constructor parameter, constructor, enum entry or typealias
 * @property file the file that declares it
 * @property pkg the package's name, or "" for the default package
 * @property kind the neutral kind
 * @property languageKind Kotlin's own word for it
 * @property name the declared name
 * @property path the path inside the package, before any overload signature
 * @property sig the parameter types for an overload, such as `(BookId)`; "" for other symbols
 * @property owner the symbol that owns it, or null for a top-level symbol
 */
class Sym(
  val decl: KtElement,
  val file: SourceFile,
  val pkg: String,
  val kind: String,
  val languageKind: String,
  val name: String,
  val path: String,
  val sig: String,
  val owner: Sym?,
) {
  /** The symbol's ID, set once every symbol of the run is known. */
  var id: String = ""

  /** True for an `actual` declaration, which yields the plain ID to its `expect` declaration. */
  var actual = false

  /** The fields after `location`, in the order that the document holds them. */
  val extra = LinkedHashMap<String, Any?>()

  /** The first and last line of the declaration. */
  var lines = 0 to 0

  /** Reports whether code may call it. */
  val callable: Boolean
    get() = kind == "function" || kind == "method" || kind == "constructor"

  /** Reports whether it declares a type that other code may name. */
  val type: Boolean
    get() = kind in setOf("class", "interface", "enum", "type_alias")

  /** The ID of the package's container. */
  val unit: String
    get() = "kt:pkg:" + pkg.ifEmpty { "(default)" }
}
