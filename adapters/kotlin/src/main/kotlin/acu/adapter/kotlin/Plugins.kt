// Finds entry points: main functions (kotlin-main), Ktor's routing DSL
// (ktor), and Spring MVC's annotations (spring-mvc).

package acu.adapter.kotlin

import com.intellij.psi.PsiElement
import com.intellij.psi.util.PsiTreeUtil
import org.jetbrains.kotlin.analysis.api.KaSession
import org.jetbrains.kotlin.analysis.api.evaluation.evaluate
import org.jetbrains.kotlin.analysis.api.resolution.resolveSymbol
import org.jetbrains.kotlin.analysis.api.symbols.KaCallableSymbol
import org.jetbrains.kotlin.lexer.KtTokens
import org.jetbrains.kotlin.psi.KtCallExpression
import org.jetbrains.kotlin.psi.KtClass
import org.jetbrains.kotlin.psi.KtCollectionLiteralExpression
import org.jetbrains.kotlin.psi.KtExpression
import org.jetbrains.kotlin.psi.KtFile
import org.jetbrains.kotlin.psi.KtLambdaExpression
import org.jetbrains.kotlin.psi.KtNameReferenceExpression
import org.jetbrains.kotlin.psi.KtNamedFunction
import org.jetbrains.kotlin.psi.KtObjectDeclaration
import org.jetbrains.kotlin.psi.KtQualifiedExpression
import org.jetbrains.kotlin.psi.KtStringTemplateExpression
import org.jetbrains.kotlin.psi.KtThisExpression
import org.jetbrains.kotlin.psi.KtValueArgument

/**
 * Runs the request's plugins over the map's files.
 *
 * @property s an analysis session of the main module
 * @property ex the run's extractor
 * @property files the map's files with their syntax trees
 */
class Plugins(private val s: KaSession, private val ex: Extractor, private val files: List<Pair<SourceFile, KtFile>>) {
  /** The plugins' names and the steps that need no session. */
  companion object {
    /** The plugins that the adapter knows, sorted. */
    val KNOWN = listOf("kotlin-main", "ktor", "spring-mvc")

    /** Ktor's verbs, each a function that registers a route for one HTTP method. */
    private val VERBS = setOf("get", "post", "put", "delete", "patch", "head", "options")

    /** Spring's stereotype annotations that mark a controller. */
    private val CONTROLLERS =
      setOf("org.springframework.stereotype.Controller", "org.springframework.web.bind.annotation.RestController")

    /** Spring's mapping annotations, each with its HTTP method; null for `@RequestMapping`. */
    private val MAPPINGS =
      mapOf(
        "org.springframework.web.bind.annotation.GetMapping" to "GET",
        "org.springframework.web.bind.annotation.PostMapping" to "POST",
        "org.springframework.web.bind.annotation.PutMapping" to "PUT",
        "org.springframework.web.bind.annotation.DeleteMapping" to "DELETE",
        "org.springframework.web.bind.annotation.PatchMapping" to "PATCH",
        "org.springframework.web.bind.annotation.RequestMapping" to null,
      )

    /** Fails on a plugin that the adapter does not know, with a message that names the known ones. */
    fun check(plugins: List<String>) {
      for (p in plugins) {
        if (p !in KNOWN) {
          throw IllegalArgumentException(
            "the entry-point plugin $p is unknown; the Kotlin adapter knows ${KNOWN.joinToString(", ")}"
          )
        }
      }
    }

    /** Keeps entry point IDs apart with `@<file>:<line>`, and sorts the entries by ID. */
    fun finish(entries: List<Map<String, Any?>>): List<Map<String, Any?>> {
      val out = ArrayList<MutableMap<String, Any?>>()
      val sorted = entries.sortedWith(
        compareBy({ it["id"] as String }, { (it["registeredAt"] as Map<*, *>)["path"] as String },
          { (it["registeredAt"] as Map<*, *>)["line"] as Int })
      )
      val seen = HashSet<String>()
      for (e in sorted) {
        val m = LinkedHashMap(e)
        if (!seen.add(m["id"] as String)) {
          val at = m["registeredAt"] as Map<*, *>
          m["id"] = "${m["id"]}@${at["path"]}:${at["line"]}"
        }
        out.add(m)
      }
      return out.sortedBy { it["id"] as String }
    }

    /** Joins a route's prefix and path into one path that starts with a slash. */
    fun join(prefix: String, path: String): String {
      val parts = (prefix.split('/') + path.split('/')).filter { it.isNotEmpty() }
      return "/" + parts.joinToString("/")
    }
  }

  /** Resolves symbols to the map. */
  private val r = Resolve(s, ex)

  /** The map's source files by their syntax trees. */
  private val sources = files.associate { (f, kt) -> kt to f }

  /** The entry points found so far. */
  private val out = ArrayList<Map<String, Any?>>()

  /** Runs the request's plugins and returns their entry points. */
  fun run(): List<Map<String, Any?>> {
    if ("kotlin-main" in ex.req.plugins) mains()
    if ("ktor" in ex.req.plugins) ktor()
    if ("spring-mvc" in ex.req.plugins) spring()
    return out
  }

  /** Builds `registeredAt` for an element. */
  private fun at(e: PsiElement): Map<String, Any?> {
    val kt = e.containingFile as KtFile
    return linkedMapOf("path" to sources.getValue(kt).rel, "line" to ex.line(kt, e.textOffset))
  }

  /** Finds the `main` functions that the JVM can start. */
  private fun mains() {
    for (sym in ex.syms) {
      val fn = sym.decl as? KtNamedFunction ?: continue
      if (fn.name != "main" || fn.receiverTypeReference != null || fn.typeParameters.isNotEmpty()) continue
      if (fn.hasModifier(KtTokens.PRIVATE_KEYWORD)) continue
      val type = fn.typeReference?.text
      if (type != null && type != "Unit") continue
      val params = fn.valueParameters
      val arrayOfStrings = params.size == 1 &&
        (params[0].typeReference?.text?.replace(" ", "") in setOf("Array<String>", "Array<outString>") ||
          (params[0].isVarArg && params[0].typeReference?.text == "String"))
      val name = when (val owner = sym.owner?.decl) {
        null -> if (params.isEmpty() || arrayOfStrings) facade(fn.containingKtFile) else null
        is KtObjectDeclaration -> {
          val jvmStatic = fn.annotationEntries.any { it.shortName?.asString() == "JvmStatic" }
          when {
            !jvmStatic || !arrayOfStrings -> null
            owner.isCompanion() -> sym.owner.owner?.name
            else -> owner.name
          }
        }
        else -> null
      } ?: continue
      out.add(
        linkedMapOf(
          "id" to "cli:$name", "kind" to "cli", "name" to name, "handler" to sym.id, "registeredAt" to at(fn),
          "plugin" to "kotlin-main",
        )
      )
    }
  }

  /** Returns the name of the JVM class that holds a file's top-level functions. */
  private fun facade(kt: KtFile): String {
    val jvmName = kt.fileAnnotationList?.annotationEntries?.firstOrNull { it.shortName?.asString() == "JvmName" }
    val given = (jvmName?.valueArguments?.firstOrNull()?.getArgumentExpression() as? KtStringTemplateExpression)?.let(::literal)
    if (given != null) return given
    val base = kt.name.removeSuffix(".kt").map { if (it.isLetterOrDigit() || it == '_') it else '_' }.joinToString("")
    return base.replaceFirstChar { it.uppercase() } + "Kt"
  }

  /** Reports whether a call goes to Ktor's server code, or to nothing that the session knows. */
  private fun ktorCall(c: KtCallExpression): Boolean =
    with(s) {
      val k = runCatching { c.resolveSymbol() }.getOrNull() ?: return true
      return (k as? KaCallableSymbol)?.callableId?.packageName?.asString()?.startsWith("io.ktor.server") == true
    }

  /** Reports whether a call names a function without an explicit receiver, or on `this`. */
  private fun bare(c: KtCallExpression): Boolean {
    val q = c.parent as? KtQualifiedExpression ?: return true
    return q.selectorExpression !== c || q.receiverExpression is KtThisExpression
  }

  /** Returns a call's simple name, or null. */
  private fun nameOf(c: KtCallExpression): String? = (c.calleeExpression as? KtNameReferenceExpression)?.getReferencedName()

  /** Returns a call's last lambda, or null. */
  private fun lambdaOf(c: KtCallExpression): KtLambdaExpression? =
    c.lambdaArguments.lastOrNull()?.getLambdaExpression()
      ?: c.valueArguments.lastOrNull()?.getArgumentExpression() as? KtLambdaExpression

  /** Returns the text of a string argument, a constant that the compiler folds, or null. */
  private fun text(e: KtExpression?): String? =
    with(s) {
      if (e == null) return null
      if (e is KtStringTemplateExpression && !e.hasInterpolation()) return literal(e)
      return runCatching { e.evaluate()?.value as? String }.getOrNull()
    }

  /** Finds Ktor's routes: in `routing { }` blocks, and in functions on `Route` that blocks call. */
  private fun ktor() {
    val scopes = ex.syms.filter { sym ->
      val fn = sym.decl as? KtNamedFunction
      val recv = fn?.receiverTypeReference?.text?.substringAfterLast('.')?.removeSuffix("?")
      fn != null && fn.bodyExpression != null && recv in setOf("Route", "Routing", "RoutingRoot")
    }.toSet()
    val reached = HashSet<Sym>()
    for (sym in ex.syms.sortedBy { it.id }) {
      if (!sym.callable) continue
      val body = (sym.decl as? KtNamedFunction)?.bodyExpression ?: continue
      for (c in PsiTreeUtil.collectElementsOfType(body, KtCallExpression::class.java)) {
        if (nameOf(c) != "routing" || !ktorCall(c)) continue
        val lambda = lambdaOf(c) ?: continue
        if (PsiTreeUtil.getParentOfType(c, KtCallExpression::class.java)?.let { nameOf(it) == "routing" } == true) continue
        scope(lambda, "", null, sym, scopes, reached, listOf(sym))
      }
    }
    for (sym in scopes.sortedBy { it.id }) {
      if (sym in reached) continue
      (sym.decl as KtNamedFunction).bodyExpression?.let { scope(it, "", null, sym, scopes, reached, listOf(sym)) }
    }
  }

  /** Walks one routing block: routes, prefixes, methods, and calls into other route functions. */
  private fun scope(
    e: PsiElement,
    prefix: String,
    method: String?,
    registrar: Sym,
    scopes: Set<Sym>,
    reached: MutableSet<Sym>,
    stack: List<Sym>,
  ): Unit =
    with(s) {
      if (e is KtCallExpression && bare(e)) {
        val name = nameOf(e)
        val args = e.valueArguments.filter { it.getArgumentExpression() !is KtLambdaExpression }
        val lambda = lambdaOf(e)
        when {
          name == "route" && lambda != null && ktorCall(e) -> {
            val path = text(args.firstOrNull()?.getArgumentExpression()) ?: ""
            val m = args.getOrNull(1)?.let(::httpMethod) ?: method
            scope(lambda, join(prefix, path), m, registrar, scopes, reached, stack)
            return
          }
          name == "method" && lambda != null && ktorCall(e) -> {
            scope(lambda, prefix, args.firstOrNull()?.let(::httpMethod) ?: method, registrar, scopes, reached, stack)
            return
          }
          name in VERBS && lambda != null && ktorCall(e) -> {
            val path = if (args.isEmpty()) "" else text(args.first().getArgumentExpression()) ?: return
            route(e, name!!.uppercase(), join(prefix, path), registrar)
            return
          }
          name == "handle" && lambda != null && method != null && ktorCall(e) -> {
            route(e, method, join(prefix, ""), registrar)
            return
          }
        }
        val target = r.targets(e).firstOrNull()
        if (target != null && target in scopes && target !in stack) {
          reached.add(target)
          (target.decl as KtNamedFunction).bodyExpression?.let { scope(it, prefix, method, target, scopes, reached, stack + target) }
        }
      }
      var c = e.firstChild
      while (c != null) {
        scope(c, prefix, method, registrar, scopes, reached, stack)
        c = c.nextSibling
      }
    }

  /** Reads an HTTP method from an argument such as `HttpMethod.Post`. */
  private fun httpMethod(a: KtValueArgument): String? =
    a.getArgumentExpression()?.text?.substringAfterLast('.')?.uppercase()?.takeIf { it.all(Char::isLetter) }

  /** Adds one Ktor route, whose handler sits inline in the registering function. */
  private fun route(c: KtCallExpression, method: String, path: String, registrar: Sym) {
    out.add(
      linkedMapOf(
        "id" to "http:$method $path", "kind" to "http", "name" to "$method $path", "method" to method, "path" to path,
        "handler" to registrar.id, "inline" to true, "registrar" to registrar.id, "registeredAt" to at(c),
        "plugin" to "ktor",
      )
    )
  }

  /** Finds Spring MVC's routes on controller classes. */
  private fun spring() {
    for (cls in ex.syms) {
      val c = cls.decl as? KtClass ?: continue
      if (c.annotationEntries.none { r.annotation(it, CONTROLLERS) != null }) continue
      val classMapping = c.annotationEntries.firstOrNull {
        r.annotation(it, MAPPINGS.keys) == "org.springframework.web.bind.annotation.RequestMapping"
      }
      val prefix = classMapping?.let { paths(it).firstOrNull() } ?: ""
      for (sym in ex.syms) {
        if (sym.owner !== cls) continue
        val fn = sym.decl as? KtNamedFunction ?: continue
        for (a in fn.annotationEntries) {
          val fq = r.annotation(a, MAPPINGS.keys) ?: continue
          val methods = MAPPINGS[fq]?.let { listOf(it) } ?: requestMethods(a)
          for (p in paths(a).ifEmpty { listOf("") }) {
            for (m in methods) {
              val path = join(prefix, p)
              out.add(
                linkedMapOf(
                  "id" to "http:$m $path", "kind" to "http", "name" to "$m $path", "method" to m, "path" to path,
                  "handler" to sym.id, "registeredAt" to at(fn), "plugin" to "spring-mvc",
                )
              )
            }
          }
        }
      }
    }
  }

  /** Reads the paths of a mapping annotation: `value` or `path`, or its first argument. */
  private fun paths(a: org.jetbrains.kotlin.psi.KtAnnotationEntry): List<String> {
    val arg = a.valueArguments.firstOrNull { it.getArgumentName()?.asName?.asString() in setOf("value", "path") }
      ?: a.valueArguments.firstOrNull { it.getArgumentName() == null }
      ?: return emptyList()
    return elements(arg.getArgumentExpression()).mapNotNull(::text)
  }

  /** Reads the HTTP methods that `@RequestMapping(method = …)` names, or `ANY`. */
  private fun requestMethods(a: org.jetbrains.kotlin.psi.KtAnnotationEntry): List<String> {
    val arg = a.valueArguments.firstOrNull { it.getArgumentName()?.asName?.asString() == "method" } ?: return listOf("ANY")
    return elements(arg.getArgumentExpression()).map { it.text.substringAfterLast('.') }.ifEmpty { listOf("ANY") }
  }

  /** Lists the elements of an array argument (`[a, b]` or `arrayOf(a, b)`), or the argument itself. */
  private fun elements(e: KtExpression?): List<KtExpression> =
    when (e) {
      null -> emptyList()
      is KtCollectionLiteralExpression -> e.getInnerExpressions()
      is KtCallExpression ->
        if (nameOf(e) == "arrayOf") e.valueArguments.mapNotNull { it.getArgumentExpression() } else listOf(e)
      else -> listOf(e)
    }
}
