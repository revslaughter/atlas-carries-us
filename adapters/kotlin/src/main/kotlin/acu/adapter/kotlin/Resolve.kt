// Turns the session's answers into symbols of the map: a resolved symbol to
// its Sym, a type to the IDs it names, an annotation to its qualified name.

package acu.adapter.kotlin

import org.jetbrains.kotlin.analysis.api.KaSession
import org.jetbrains.kotlin.analysis.api.resolution.isSuccessful
import org.jetbrains.kotlin.analysis.api.resolution.symbols
import org.jetbrains.kotlin.analysis.api.resolution.tryResolveSymbols
import org.jetbrains.kotlin.analysis.api.symbols.KaCallableSymbol
import org.jetbrains.kotlin.analysis.api.symbols.KaClassLikeSymbol
import org.jetbrains.kotlin.analysis.api.symbols.KaSymbol
import org.jetbrains.kotlin.analysis.api.symbols.KaSymbolOrigin
import org.jetbrains.kotlin.analysis.api.symbols.KaValueParameterSymbol
import org.jetbrains.kotlin.analysis.api.symbols.fakeOverrideOriginal
import org.jetbrains.kotlin.analysis.api.types.KaClassType
import org.jetbrains.kotlin.analysis.api.types.KaDefinitelyNotNullType
import org.jetbrains.kotlin.analysis.api.types.KaErrorType
import org.jetbrains.kotlin.analysis.api.types.KaFlexibleType
import org.jetbrains.kotlin.analysis.api.types.KaIntersectionType
import org.jetbrains.kotlin.analysis.api.types.KaType
import org.jetbrains.kotlin.analysis.api.types.KaTypeParameterType
import org.jetbrains.kotlin.analysis.api.types.type
import org.jetbrains.kotlin.psi.KtAnnotationEntry
import org.jetbrains.kotlin.resolution.KtResolvable

/**
 * Answers questions about resolved code inside one analysis.
 *
 * @property s the analysis session
 * @property ex the run's extractor, which knows the map's symbols
 */
class Resolve(val s: KaSession, val ex: Extractor) {
  /** Returns the symbol of the map that a resolved symbol names, or null for a symbol outside the map. */
  fun target(k: KaSymbol?): Sym? =
    with(s) {
      if (k == null || k is KaValueParameterSymbol) return null
      val x = if (k is KaCallableSymbol) k.fakeOverrideOriginal else k
      // A data class's copy, an implicit constructor and kin point at the class; they make no use of it.
      if (x is KaCallableSymbol && x.origin == KaSymbolOrigin.SOURCE_MEMBER_GENERATED) return null
      if (x is KaClassLikeSymbol) {
        val bySource = x.psi?.let { ex.byDecl[it] }
        return bySource ?: x.classId?.let { ex.byClassId[it.asString()] }
      }
      val psi = x.psi ?: return null
      return ex.byDecl[psi]
    }

  /**
   * Returns the symbols of the map that an element names. A call that the
   * session finds ambiguous between an expect declaration and its actual
   * ones names the expect declaration, as in common code.
   */
  fun targets(e: KtResolvable): List<Sym> =
    with(s) {
      val attempt = runCatching { e.tryResolveSymbols() }.getOrNull() ?: return emptyList()
      val found = attempt.symbols.mapNotNull(::target).distinct()
      if (attempt.isSuccessful) return found
      val base = found.map { it.id.substringBefore('@') }.distinct()
      val expect = found.filter { !it.actual }
      return if (base.size == 1 && expect.size == 1 && found.size > 1) expect else emptyList()
    }

  /** Returns the qualified name of a resolved class or callable's package, or null. */
  fun packageOf(k: KaSymbol): String? =
    when (k) {
      is KaClassLikeSymbol -> k.classId?.packageFqName?.asString()
      is KaCallableSymbol -> k.callableId?.packageName?.asString()
      else -> null
    }

  /** Adds the IDs of the map's types that a type names: type arguments, bounds and aliases included. */
  fun refs(t: KaType, out: MutableSet<String>, depth: Int = 0) {
    if (depth > 8) return
    t.abbreviation?.let { a -> target(a.symbol)?.let { out.add(it.id) } }
    when (t) {
      is KaClassType -> {
        target(t.symbol)?.takeIf { it.type }?.let { out.add(it.id) }
        for (a in t.typeArguments) a.type?.let { refs(it, out, depth + 1) }
      }
      is KaFlexibleType -> refs(t.lowerBound, out, depth + 1)
      is KaDefinitelyNotNullType -> refs(t.original, out, depth + 1)
      is KaTypeParameterType -> for (b in t.symbol.upperBounds) refs(b, out, depth + 1)
      is KaIntersectionType -> for (c in t.conjuncts) refs(c, out, depth + 1)
      else -> {}
    }
  }

  /** Returns the sorted IDs that a type names. */
  fun refs(t: KaType?): List<String> {
    if (t == null) return emptyList()
    val out = sortedSetOf<String>()
    refs(t, out)
    return out.toList()
  }

  /** Returns an annotation's qualified name as the session resolves it, or null. */
  fun annotation(a: KtAnnotationEntry): String? =
    with(s) {
      val t = a.typeReference?.type ?: return null
      if (t is KaErrorType) return null
      val alias = t.abbreviation?.classId?.asSingleFqName()?.asString()
      val cls = (t as? KaClassType)?.classId?.asSingleFqName()?.asString()
      alias ?: cls
    }

  /** Returns an annotation's qualified name, resolved or matched against known names through the file's imports. */
  fun annotation(a: KtAnnotationEntry, known: Collection<String>): String? {
    val written = a.typeReference?.text ?: return null
    val resolved = annotation(a)
    if (resolved != null && resolved in known) return resolved
    val alias = with(s) { (a.typeReference?.type as? KaClassType)?.classId?.asSingleFqName()?.asString() }
    if (alias != null && alias in known) return alias
    if (resolved != null) return null
    return Names.match(a.containingKtFile, written, known)
  }
}
