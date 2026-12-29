// Fills in the symbols of one file with the session's help: docs, modifiers,
// signatures and types, and every edge that starts there; then the file's
// imports between packages.

package acu.adapter.kotlin

import com.intellij.psi.PsiElement
import com.intellij.psi.util.PsiTreeUtil
import org.jetbrains.kotlin.analysis.api.KaSession
import org.jetbrains.kotlin.analysis.api.evaluation.evaluate
import org.jetbrains.kotlin.analysis.api.renderer.types.impl.KaTypeRendererForSource
import org.jetbrains.kotlin.analysis.api.renderer.render
import org.jetbrains.kotlin.analysis.api.resolution.resolveSymbols
import org.jetbrains.kotlin.analysis.api.symbols.KaCallableSymbol
import org.jetbrains.kotlin.analysis.api.symbols.KaClassKind
import org.jetbrains.kotlin.analysis.api.symbols.KaClassSymbol
import org.jetbrains.kotlin.analysis.api.symbols.KaDeclarationSymbol
import org.jetbrains.kotlin.analysis.api.symbols.KaPackageSymbol
import org.jetbrains.kotlin.analysis.api.symbols.KaSymbol
import org.jetbrains.kotlin.analysis.api.symbols.directlyOverriddenSymbols
import org.jetbrains.kotlin.analysis.api.symbols.getExpectsForActual
import org.jetbrains.kotlin.analysis.api.symbols.symbol
import org.jetbrains.kotlin.analysis.api.types.KaClassType
import org.jetbrains.kotlin.analysis.api.types.KaType
import org.jetbrains.kotlin.analysis.api.types.type
import org.jetbrains.kotlin.kdoc.psi.api.KDoc
import org.jetbrains.kotlin.kdoc.psi.impl.KDocName
import org.jetbrains.kotlin.lexer.KtModifierKeywordToken
import org.jetbrains.kotlin.lexer.KtTokens
import org.jetbrains.kotlin.psi.KtAnnotationEntry
import org.jetbrains.kotlin.psi.KtArrayAccessExpression
import org.jetbrains.kotlin.psi.KtBinaryExpression
import org.jetbrains.kotlin.psi.KtCallElement
import org.jetbrains.kotlin.psi.KtCallableReferenceExpression
import org.jetbrains.kotlin.psi.KtClass
import org.jetbrains.kotlin.psi.KtClassOrObject
import org.jetbrains.kotlin.psi.KtDeclaration
import org.jetbrains.kotlin.psi.KtDelegatedSuperTypeEntry
import org.jetbrains.kotlin.psi.KtElement
import org.jetbrains.kotlin.psi.KtEnumEntry
import org.jetbrains.kotlin.psi.KtFile
import org.jetbrains.kotlin.psi.KtImportDirective
import org.jetbrains.kotlin.psi.KtModifierListOwner
import org.jetbrains.kotlin.psi.KtNameReferenceExpression
import org.jetbrains.kotlin.psi.KtNamedFunction
import org.jetbrains.kotlin.psi.KtPackageDirective
import org.jetbrains.kotlin.psi.KtParameter
import org.jetbrains.kotlin.psi.KtPrimaryConstructor
import org.jetbrains.kotlin.psi.KtProperty
import org.jetbrains.kotlin.psi.KtPropertyDelegate
import org.jetbrains.kotlin.psi.KtReferenceExpression
import org.jetbrains.kotlin.psi.KtSecondaryConstructor
import org.jetbrains.kotlin.psi.KtStringTemplateExpression
import org.jetbrains.kotlin.psi.KtSuperTypeCallEntry
import org.jetbrains.kotlin.psi.KtTreeVisitorVoid
import org.jetbrains.kotlin.psi.KtTypeAlias
import org.jetbrains.kotlin.psi.KtTypeParameterListOwner
import org.jetbrains.kotlin.psi.KtUnaryExpression
import org.jetbrains.kotlin.psi.KtValueArgumentName
import org.jetbrains.kotlin.resolution.KtResolvable
import org.jetbrains.kotlin.types.Variance

/**
 * Builds the fields and edges of one file's symbols.
 *
 * @property s the analysis session of the file
 * @property ex the run's extractor
 * @property f the file
 * @property kt the file's syntax tree
 */
class Details(private val s: KaSession, private val ex: Extractor, private val f: SourceFile, private val kt: KtFile) {
  /** Resolves symbols and types to the map. */
  private val r = Resolve(s, ex)

  /** Fills in every symbol of the file, then the file's imports. */
  fun run() {
    for (sym in ex.syms) {
      if (sym.file === f) fields(sym)
    }
    uses()
    ex.noteGenerators(kt, PsiTreeUtil.collectElementsOfType(kt, KtAnnotationEntry::class.java), r::annotation)
  }

  /** Fills in one symbol. */
  private fun fields(sym: Sym): Unit =
    with(s) {
      val d = sym.decl
      doc(sym)?.let { sym.extra["doc"] = it }
      when (d) {
        is KtEnumEntry -> calls(sym, listOf(d.initializerList, d.body))
        is KtClassOrObject -> {
          (d as? KtClass)?.typeParameterList?.let { sym.extra["typeParams"] = it.text }
          supertypes(sym, d)
        }
        is KtNamedFunction -> {
          val sig = signature(sym, d, d.valueParameters, d.receiverTypeReference?.text, d.typeReference?.text)
          d.typeParameterList?.let { sig["typeParams"] = it.text }
          sym.extra["signature"] = sig
          overrides(sym)
          calls(sym, listOf(d.valueParameterList, d.bodyExpression))
        }
        is KtPrimaryConstructor -> {
          sym.extra["signature"] = signature(sym, d, d.valueParameters, null, null)
          val cls = d.getContainingClassOrObject()
          calls(sym, listOf(d.valueParameterList) + constructorCode(cls))
        }
        is KtSecondaryConstructor -> {
          sym.extra["signature"] = signature(sym, d, d.valueParameters, null, null)
          val cls = d.getContainingClassOrObject()
          val extra =
            if (cls is KtClass && cls.primaryConstructor == null && d.getDelegationCallOrNull()?.isCallToThis != true) {
              constructorCode(cls)
            } else {
              emptyList()
            }
          calls(sym, listOf(d.valueParameterList, d.getDelegationCallOrNull(), d.bodyExpression) + extra)
        }
        is KtProperty -> {
          property(sym, d.typeReference?.text, d.symbol.returnType)
          if (sym.kind == "constant") d.initializer?.let { sym.extra["value"] = cut(it.text) }
          overrides(sym)
          calls(sym, listOf(d.initializer, d.delegate) + d.accessors)
        }
        is KtParameter -> property(sym, d.typeReference?.text, d.symbol.returnType)
        is KtTypeAlias -> {
          val t = d.getTypeReference()
          if (t != null) sym.extra["type"] = typeText(t.text, t.type)
          d.typeParameterList?.let { sym.extra["typeParams"] = it.text }
        }
        else -> {}
      }
      sym.extra["modifiers"] = ex.modifiers(d)
      sym.extra["annotations"] = ex.annotations(d)
      if (sym.actual) expect(sym)
    }

  /** Lists the code that runs in a class's constructors: supertype calls, delegates and `init` blocks. */
  private fun constructorCode(cls: KtClassOrObject): List<PsiElement?> {
    val out = ArrayList<PsiElement?>()
    for (e in cls.superTypeListEntries) {
      when (e) {
        is KtSuperTypeCallEntry -> out.add(e)
        is KtDelegatedSuperTypeEntry -> out.add(e.delegateExpression)
        else -> {}
      }
    }
    out.addAll(cls.getAnonymousInitializers())
    return out
  }

  /** Sets a property's type and records its `field_type` edges. */
  private fun property(sym: Sym, written: String?, type: KaType) {
    sym.extra["type"] = typeText(written, type)
    for (id in r.refs(type)) ex.edge(sym.id, id, "field_type", 0)
  }

  /** Builds `{text, refs}` for a type, as written or as the session inferred it. */
  private fun typeText(written: String?, type: KaType): Map<String, Any?> {
    val m = linkedMapOf<String, Any?>("text" to (written ?: render(type)))
    val refs = r.refs(type)
    if (refs.isNotEmpty()) m["refs"] = refs
    return m
  }

  /** Writes a type with short names, as a person would write it. */
  private fun render(t: KaType): String = with(s) { t.render(KaTypeRendererForSource.WITH_SHORT_NAMES, Variance.INVARIANT) }

  /** Builds a callable's signature and records its `param_type` and `return_type` edges. */
  private fun signature(
    sym: Sym,
    d: KtDeclaration,
    params: List<KtParameter>,
    receiver: String?,
    result: String?,
  ): MutableMap<String, Any?> =
    with(s) {
      val k = d.symbol as? KaCallableSymbol
      val out = ArrayList<Any?>()
      if (receiver != null && k != null) {
        val t = k.receiverParameter?.returnType
        val p = linkedMapOf<String, Any?>("name" to "this", "type" to receiver)
        val refs = r.refs(t)
        if (refs.isNotEmpty()) p["refs"] = refs
        refs.forEach { ex.edge(sym.id, it, "param_type", 0) }
        out.add(p)
      }
      for (p in params) {
        val t = p.symbol.returnType
        val m = linkedMapOf<String, Any?>("name" to p.name, "type" to (p.typeReference?.text ?: render(t)))
        val refs = r.refs(t)
        if (refs.isNotEmpty()) m["refs"] = refs
        refs.forEach { ex.edge(sym.id, it, "param_type", 0) }
        p.defaultValue?.let {
          m["optional"] = true
          m["default"] = cut(it.text)
        }
        if (p.isVarArg) m["rest"] = true
        out.add(m)
      }
      val results = ArrayList<Any?>()
      if (sym.kind != "constructor" && k != null) {
        val rt = k.returnType
        val text = result ?: if ((d as? KtNamedFunction)?.hasBlockBody() == true) null else render(rt)
        if (text != null && text != "Unit") {
          val m = linkedMapOf<String, Any?>("type" to text)
          val refs = r.refs(rt)
          if (refs.isNotEmpty()) m["refs"] = refs
          results.add(m)
        }
        r.refs(rt).forEach { ex.edge(sym.id, it, "return_type", 0) }
      }
      linkedMapOf("params" to out, "results" to results, "text" to header(d))
    }

  /** Writes a declaration without its annotations, its doc and its body. */
  private fun header(d: KtDeclaration): String {
    val mods = d.modifierList?.node?.getChildren(null).orEmpty()
      .filter { it.elementType is KtModifierKeywordToken }
      .map { it.text }
    val start = d.modifierList?.textRange?.endOffset ?: ex.lines(f, d).let { _ -> firstCode(d) }
    val end = when (d) {
      is KtNamedFunction -> d.equalsToken?.textRange?.startOffset ?: d.bodyBlockExpression?.textRange?.startOffset
      is KtSecondaryConstructor -> d.getDelegationCallOrNull()?.textRange?.startOffset?.let { o ->
        kt.text.lastIndexOf(':', o).takeIf { it >= d.textRange.startOffset } ?: o
      } ?: d.bodyExpression?.textRange?.startOffset
      else -> null
    } ?: d.textRange.endOffset
    val rest = kt.text.substring(start, maxOf(start, end))
    val text = (mods + rest).joinToString(" ").replace(Regex("\\s+"), " ").trim()
    return if (d is KtPrimaryConstructor) {
      val name = d.getContainingClassOrObject().name ?: ""
      (mods + listOf(if (d.getConstructorKeyword() != null) rest.trim() else name + rest.trim())).joinToString(" ")
        .replace(Regex("\\s+"), " ").trim()
    } else {
      text
    }
  }

  /** Returns the offset of a declaration's first token after its doc comment. */
  private fun firstCode(d: PsiElement): Int {
    var c = d.firstChild
    while (c != null && (c is KDoc || c is com.intellij.psi.PsiComment || c is com.intellij.psi.PsiWhiteSpace)) {
      c = c.nextSibling
    }
    return c?.textRange?.startOffset ?: d.textRange.startOffset
  }

  /** Records the `extends`, `implements` and `satisfies` of a class. */
  private fun supertypes(sym: Sym, d: KtClassOrObject): Unit =
    with(s) {
      val satisfies = ArrayList<String>()
      for (e in d.superTypeListEntries) {
        val tr = e.typeReference ?: continue
        val t = tr.type
        val target = (t as? KaClassType)?.let { r.target(it.symbol) }?.takeIf { it.type }
        if (target != null) {
          val iface = target.kind == "interface" ||
            (t.symbol as? KaClassSymbol)?.classKind == KaClassKind.INTERFACE
          val kind = if (iface && sym.kind != "interface") "implements" else "extends"
          ex.edge(sym.id, target.id, kind, 0)
        } else {
          val fq = (t as? KaClassType)?.classId?.asSingleFqName()?.asString()
          if (fq != "kotlin.Any" && fq != "kotlin.Enum") satisfies.add(tr.text.replace(Regex("\\s+"), " "))
        }
      }
      sym.extra["satisfies"] = satisfies
    }

  /** Records `overrides` edges to the nearest members of the map that a member overrides. */
  private fun overrides(sym: Sym): Unit =
    with(s) {
      val k = (sym.decl as? KtDeclaration)?.symbol as? KaCallableSymbol ?: return
      val queue = ArrayDeque(k.directlyOverriddenSymbols.toList())
      val seen = HashSet<KaSymbol>()
      while (queue.isNotEmpty()) {
        val o = queue.removeFirst()
        if (!seen.add(o)) continue
        val t = r.target(o)
        if (t != null && t !== sym) ex.edge(sym.id, t.id, "overrides", 0) else queue.addAll(o.directlyOverriddenSymbols)
      }
    }

  /** Links an `actual` declaration to its `expect` declaration with an `implements` edge. */
  private fun expect(sym: Sym): Unit =
    with(s) {
      val k = (sym.decl as? KtDeclaration)?.symbol
      var targets = k?.getExpectsForActual().orEmpty().mapNotNull { r.target(it) }.filter { it !== sym }
      if (targets.isEmpty()) {
        val base = sym.id.substringBefore('@')
        targets = ex.syms.filter { it.id == base && isExpect(it) }
      }
      for (t in targets) {
        ex.edge(sym.id, t.id, "implements", 0)
        ex.expectActual++
      }
    }

  /** Reports whether a symbol, or a class around it, carries `expect`. */
  private fun isExpect(sym: Sym): Boolean {
    var x: Sym? = sym
    while (x != null) {
      if ((x.decl as? KtModifierListOwner)?.hasModifier(KtTokens.EXPECT_KEYWORD) == true) return true
      x = x.owner
    }
    return false
  }

  /** Records the calls in some code, for a symbol. */
  private fun calls(from: Sym, roots: List<PsiElement?>) {
    for (root in roots) {
      root ?: continue
      root.accept(object : KtTreeVisitorVoid() {
        override fun visitAnnotationEntry(annotationEntry: KtAnnotationEntry) {}

        override fun visitKtElement(element: KtElement) {
          call(from, element)
          super.visitKtElement(element)
        }
      })
    }
  }

  /** Records the call that one element makes, if it makes one to a symbol of the map. */
  private fun call(from: Sym, e: KtElement) {
    when (e) {
      is KtCallElement, is KtBinaryExpression, is KtUnaryExpression, is KtArrayAccessExpression,
      is KtCallableReferenceExpression, is KtPropertyDelegate -> {}
      else -> return
    }
    for (t in r.targets(e as KtResolvable)) {
      if (t.callable) ex.edge(from.id, t.id, "calls", ex.line(kt, e.textOffset))
    }
  }

  /** Records the packages that the file names: `imports` edges inside the map, `externalImports` outside it. */
  private fun uses(): Unit =
    with(s) {
      val unit = "kt:pkg:" + kt.packageFqName.asString().ifEmpty { "(default)" }
      kt.accept(object : KtTreeVisitorVoid() {
        override fun visitReferenceExpression(expression: KtReferenceExpression) {
          super.visitReferenceExpression(expression)
          val found = try {
            expression.resolveSymbols()
          } catch (x: RuntimeException) {
            emptyList()
          }
          if (found.isEmpty()) {
            val counted = expression is KtNameReferenceExpression && expression.parent !is KtValueArgumentName &&
              PsiTreeUtil.getParentOfType(expression, KtImportDirective::class.java, KtPackageDirective::class.java) == null
            if (counted) ex.unresolved++
            return
          }
          for (k in found) {
            if (k is KaPackageSymbol) continue
            val t = r.target(k)
            if (t != null) {
              if (t.unit != unit) ex.edge(unit, t.unit, "imports", 0)
            } else {
              r.packageOf(k)?.let { ex.externalImport(unit, it) }
            }
          }
        }
      })
      for (imp in kt.importDirectives) importGuess(unit, imp)
    }

  /** Guesses the package of an import that the session could not resolve. */
  private fun importGuess(unit: String, imp: KtImportDirective): Unit =
    with(s) {
      val path = imp.importedFqName?.asString() ?: return
      val last = imp.importedReference?.let { PsiTreeUtil.findChildrenOfType(it, KtNameReferenceExpression::class.java).lastOrNull() }
        ?: imp.importedReference as? KtNameReferenceExpression
      val resolved = (last as? KtResolvable)?.let { runCatching { it.resolveSymbols() }.getOrNull() }.orEmpty()
      if (resolved.isNotEmpty()) return
      val pkg = if (imp.isAllUnder) path else path.substringBeforeLast('.', "")
      val head = pkg.split('.').takeWhile { it.firstOrNull()?.isLowerCase() == true }.joinToString(".")
      if (head.isNotEmpty() && !ex.containers.containsKey("kt:pkg:$head")) ex.externalImport(unit, head)
    }

  /** Builds a symbol's doc: its own KDoc, or the `@property` or `@constructor` text of its class's KDoc. */
  private fun doc(sym: Sym): MutableMap<String, Any?>? {
    val d = sym.decl as? KtDeclaration ?: return null
    val own = d.docComment
    val typeParams = (d as? KtTypeParameterListOwner)?.typeParameters?.mapNotNull { it.name }?.toSet().orEmpty()
    val doc = when {
      own != null -> docs(own).of(KDocText.of(own.text), typeParams)
      d is KtParameter || d is KtPrimaryConstructor -> {
        val cls = (sym.owner?.decl as? KtClassOrObject)
        val ck = cls?.docComment ?: return null
        val k = KDocText.of(ck.text)
        if (d is KtParameter) {
          val t = k.tags.firstOrNull { it.first == "property" && it.second == d.name }
            ?: k.tags.firstOrNull { it.first == "param" && it.second == d.name && d.hasValOrVar() }
            ?: return null
          docs(ck).build(t.third, t.third, emptyList(), emptySet())
        } else {
          val c = k.tags.firstOrNull { it.first == "constructor" }
          val names = (d as KtPrimaryConstructor).valueParameters.mapNotNull { it.name }.toSet()
          val params = k.tags.filter { it.first == "param" && it.second in names }
          if (c == null && params.isEmpty()) return null
          val raw = (listOfNotNull(c?.let { "@constructor ${it.third}" }) + params.map { "@param ${it.second} ${it.third}" })
            .joinToString("\n")
          docs(ck).build(raw, c?.third ?: "", params, emptySet())
        }
      }
      else -> null
    } ?: return null
    deprecated(d)?.let { doc["deprecated"] = it }
    return doc
  }

  /** Returns the message of a `@Deprecated` annotation, "" without one, or null when the declaration has none. */
  private fun deprecated(d: KtDeclaration): String? {
    val a = d.annotationEntries.firstOrNull { it.shortName?.asString() == "Deprecated" } ?: return null
    val arg = a.valueArguments.firstOrNull()?.getArgumentExpression() as? KtStringTemplateExpression
    return arg?.let { escape(literal(it)) } ?: ""
  }

  /** Builds the doc maker for one KDoc comment, with its links resolved. */
  private fun docs(k: KDoc): Docs =
    with(s) {
      val links = HashMap<String, String?>()
      val samples = HashMap<String, String?>()
      for (n in PsiTreeUtil.collectElementsOfType(k, KDocName::class.java)) {
        if (n.parent is KDocName) continue
        val key = n.getQualifiedName().joinToString(".")
        val found = runCatching { n.resolveSymbols() }.getOrDefault(emptyList())
        links[key] = found.firstNotNullOfOrNull { r.target(it)?.id }
        samples[key] = found.firstNotNullOfOrNull { (it.psi as? KtNamedFunction)?.let(::sampleCode) }
      }
      Docs({ links[it.replace(Regex("\\s+"), "")] }, { samples[it] })
    }

  /** Returns a sample function's body without its braces. */
  private fun sampleCode(fn: KtNamedFunction): String? {
    val body = fn.bodyBlockExpression?.text ?: fn.bodyExpression?.text ?: return null
    return dedent(body.removePrefix("{").removeSuffix("}"))
  }

  /** Cuts a text to 80 characters, with white space collapsed. */
  private fun cut(text: String): String {
    val t = text.replace(Regex("\\s+"), " ").trim()
    return if (t.length > 80) t.substring(0, 79) + "…" else t
  }
}

/** Returns a string literal's text as written, without its quotes. */
fun literal(t: KtStringTemplateExpression): String = t.entries.joinToString("") { it.text }
