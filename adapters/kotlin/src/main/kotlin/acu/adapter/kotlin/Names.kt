// Matches a name as written against known qualified names, through the
// file's package and imports, for code whose libraries the session lacks.

package acu.adapter.kotlin

import org.jetbrains.kotlin.psi.KtFile

/** Finds what a written name means without the library that declares it. */
object Names {
  /**
   * Returns the qualified name from `known` that a written name, such as
   * `Test` or `org.junit.Test`, names in a file: by the name itself, a
   * single-name import, an on-demand import of its package, or the file's
   * own package. Returns null when none matches.
   */
  fun match(kt: KtFile, written: String, known: Collection<String>): String? {
    val name = written.substringBefore('<').replace(Regex("\\s+"), "").removePrefix("@")
    if (name in known) return name
    val simple = name.substringAfterLast('.')
    val head = name.substringBefore('.')
    for (fq in known.sorted()) {
      if (fq.substringAfterLast('.') != simple) continue
      val pkg = fq.substringBeforeLast('.', "")
      for (imp in kt.importDirectives) {
        val path = imp.importedFqName?.asString() ?: continue
        if (imp.isAllUnder) {
          if (path == pkg && !name.contains('.')) return fq
        } else {
          val alias = imp.aliasName ?: path.substringAfterLast('.')
          if (!name.contains('.') && alias == name && path == fq) return fq
          // An import of an outer name, such as AnnotationSpec for AnnotationSpec.Test.
          if (name.contains('.') && alias == head && "$path${name.removePrefix(head)}" == fq) return fq
        }
      }
      if (!name.contains('.') && kt.packageFqName.asString() == pkg) return fq
    }
    return null
  }
}
