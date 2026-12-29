// Builds the map of one run: the containers, the symbols with their IDs and
// fields, the edges, the tests and the entry points, every list sorted.

package acu.adapter.kotlin

import com.intellij.psi.PsiComment
import com.intellij.psi.PsiElement
import com.intellij.psi.PsiWhiteSpace
import com.intellij.psi.util.PsiTreeUtil
import java.io.File
import java.nio.file.Files
import java.nio.file.Path
import java.util.TreeMap
import java.util.TreeSet
import org.jetbrains.kotlin.analysis.api.KaSession
import org.jetbrains.kotlin.analysis.api.session.analyze
import org.jetbrains.kotlin.kdoc.psi.api.KDoc
import org.jetbrains.kotlin.lexer.KtTokens
import org.jetbrains.kotlin.psi.KtAnnotationEntry
import org.jetbrains.kotlin.psi.KtClass
import org.jetbrains.kotlin.psi.KtClassOrObject
import org.jetbrains.kotlin.psi.KtDeclaration
import org.jetbrains.kotlin.psi.KtElement
import org.jetbrains.kotlin.psi.KtEnumEntry
import org.jetbrains.kotlin.psi.KtFile
import org.jetbrains.kotlin.psi.KtModifierListOwner
import org.jetbrains.kotlin.psi.KtNamedFunction
import org.jetbrains.kotlin.psi.KtNullableType
import org.jetbrains.kotlin.psi.KtObjectDeclaration
import org.jetbrains.kotlin.psi.KtParameter
import org.jetbrains.kotlin.psi.KtPrimaryConstructor
import org.jetbrains.kotlin.psi.KtProperty
import org.jetbrains.kotlin.psi.KtSecondaryConstructor
import org.jetbrains.kotlin.psi.KtTypeAlias
import org.jetbrains.kotlin.psi.KtTypeReference
import org.jetbrains.kotlin.psi.KtUserType

/** Maps one request's code. */
class Extractor private constructor(val req: Request, val layout: Layout, private val session: Session) {
  /** The adapter's fixed facts, and the run's entry. */
  companion object {
    /** The program's name, which starts every message. */
    const val NAME = "acu-adapter-kotlin"

    /** The adapter's version. */
    const val VERSION = "0.1.0"

    /** The limits of every run, which open the output's notes. */
    val LIMITS =
      listOf(
        "Without the project's dependencies on the class path (the options classpath or classpathFile), edges to " +
          "framework and library types drop out; edges between the project's own types stay.",
        "Calls from Kotlin into the project's Java code resolve, but make no edge: the Java adapter maps the Java code.",
        "Compiler plugins (kotlinx.serialization, Compose, Parcelize) and annotation processors (kapt, KSP) do not " +
          "run, so the members that they generate do not appear.",
        "Source sets of other platforms than the JVM stay out.",
        "A call through an interface or a base class points at that type's member; the viewer follows implements, " +
          "extends and overrides edges.",
        "Calls in a property's initializer, delegate and accessors count for the property; calls in an init block " +
          "count for the constructors, and make no edge in a class without an explicit constructor.",
        "Reflection, dependency injection and proxies hide what code runs; the map shows only the calls that the code " +
          "writes.",
        "A function's ID holds its parameter types only when an overload shares its name, so adding an overload " +
          "changes the ID of the function that had none.",
        "Lambdas, local functions, anonymous objects and local classes make no symbols; their calls count for the " +
          "member around them.",
      )

    /** Packages of Kotlin's and the JDK's own libraries, which `externalImports` leaves out. */
    private val PLATFORM = Regex("^(kotlin|kotlin\\..*|java\\..*|javax\\..*|jdk\\..*|sun\\..*)$")

    /** Annotations of compiler plugins and annotation processors whose generated members do not appear. */
    val GENERATORS =
      setOf(
        "kotlinx.serialization.Serializable",
        "kotlinx.parcelize.Parcelize",
        "kotlinx.android.parcel.Parcelize",
        "com.squareup.moshi.JsonClass",
        "dagger.Component",
        "dagger.Module",
        "dagger.hilt.android.HiltAndroidApp",
        "androidx.room.Dao",
        "androidx.room.Database",
        "androidx.room.Entity",
      )

    /** Modifiers in the order of Kotlin's style guide. */
    private val MODIFIERS =
      listOf(
        KtTokens.PUBLIC_KEYWORD, KtTokens.PROTECTED_KEYWORD, KtTokens.INTERNAL_KEYWORD, KtTokens.PRIVATE_KEYWORD,
        KtTokens.EXPECT_KEYWORD, KtTokens.ACTUAL_KEYWORD, KtTokens.FINAL_KEYWORD, KtTokens.OPEN_KEYWORD,
        KtTokens.ABSTRACT_KEYWORD, KtTokens.SEALED_KEYWORD, KtTokens.CONST_KEYWORD, KtTokens.EXTERNAL_KEYWORD,
        KtTokens.OVERRIDE_KEYWORD, KtTokens.LATEINIT_KEYWORD, KtTokens.TAILREC_KEYWORD, KtTokens.VARARG_KEYWORD,
        KtTokens.SUSPEND_KEYWORD, KtTokens.INNER_KEYWORD, KtTokens.ENUM_KEYWORD, KtTokens.ANNOTATION_KEYWORD,
        KtTokens.FUN_KEYWORD, KtTokens.COMPANION_KEYWORD, KtTokens.INLINE_KEYWORD, KtTokens.VALUE_KEYWORD,
        KtTokens.INFIX_KEYWORD, KtTokens.OPERATOR_KEYWORD, KtTokens.DATA_KEYWORD,
      )

    /**
     * Maps the code that a request names.
     *
     * @param dispose frees the session afterwards; a run that ends the program may skip it
     * @throws IllegalArgumentException when the request asks for an unknown
     *   plugin or names a folder that does not exist
     */
    fun extract(req: Request, dispose: Boolean = true): Map<String, Any?> {
      Plugins.check(req.plugins)
      val layout = Projects.find(req)
      val jdk = req.optionText("jdkHome")?.let { req.root.resolve(it).normalize() } ?: Path.of(System.getProperty("java.home"))
      val session = Session.open(layout, classpath(req), jdk)
      try {
        return Extractor(req, layout, session).run()
      } finally {
        // Disposing queues work on a UI thread that outlives the session; a run that ends the program skips it.
        if (dispose) session.close()
      }
    }

    /** Reads the options `classpath` and `classpathFile` into paths. */
    private fun classpath(req: Request): List<Path> {
      val entries = ArrayList(req.optionList("classpath"))
      req.optionText("classpathFile")?.let { f ->
        val text = Files.readString(req.root.resolve(f))
        entries += text.split(File.pathSeparator, "\n").map { it.trim() }.filter { it.isNotEmpty() }
      }
      return entries.map { req.root.resolve(it).normalize() }
    }
  }

  /** The containers, by ID. */
  val containers = TreeMap<String, MutableMap<String, Any?>>()

  /** The symbols, in the order the files declare them. */
  val syms = ArrayList<Sym>()

  /** The symbols by their declarations. */
  val byDecl = HashMap<PsiElement, Sym>()

  /** The map's classes and typealiases by their class IDs, such as `org/example/Book`. */
  val byClassId = HashMap<String, Sym>()

  /** The edges: from, to and kind, to the first line and the count. */
  private val edges = HashMap<Triple<String, String, String>, IntArray>()

  /** Outside packages that each package imports. */
  val external = HashMap<String, TreeSet<String>>()

  /** The tests by the symbol they use, each by a key that keeps them sorted and apart. */
  val tests = TreeMap<String, TreeMap<String, Map<String, Any?>>>()

  /** The start offset of each line, by file. */
  private val lineStarts = HashMap<KtFile, IntArray>()

  /** How many names the session could not resolve. */
  var unresolved = 0

  /** The generator annotations in use, by qualified name. */
  val generators = TreeSet<String>()

  /** The projects of each package. */
  private val packageProjects = TreeMap<String, TreeSet<String>>()

  /** The files that hold syntax errors. */
  private val syntaxErrors = TreeSet<String>()

  /** How many `actual` declarations found their `expect` declaration. */
  var expectActual = 0

  /** The Kotlin files of the map, without the test files. */
  private val mapped: List<Pair<SourceFile, KtFile>> =
    layout.kotlin.filter { !it.test }.mapNotNull { f -> session.files[f.abs]?.let { f to it } }

  /** The test files. */
  private val testFiles: List<Pair<SourceFile, KtFile>> =
    layout.kotlin.filter { it.test }.mapNotNull { f -> session.files[f.abs]?.let { f to it } }

  /** Runs every step and returns the document. */
  private fun run(): Map<String, Any?> {
    for ((f, kt) in mapped) {
      fileContainers(f, kt)
      collect(f, kt)
    }
    assignIds()
    for ((f, kt) in mapped) {
      if (PsiTreeUtil.hasErrorElements(kt)) syntaxErrors.add(f.rel)
      analyze(kt) { Details(contextOf<KaSession>(), this, f, kt).run() }
    }
    inheritDocs()
    for ((f, kt) in testFiles) {
      analyze(kt) { Tests(contextOf<KaSession>(), this, f, kt).run() }
    }
    val entryPoints = ArrayList<Map<String, Any?>>()
    mapped.firstOrNull()?.let { (_, kt) -> analyze(kt) { entryPoints += Plugins(contextOf<KaSession>(), this, mapped).run() } }
    return document(Plugins.finish(entryPoints))
  }

  /** Adds the containers of one file: its project, its package and the file. */
  private fun fileContainers(f: SourceFile, kt: KtFile) {
    val p = f.project
    val mod = "kt:mod:${p.name}"
    containers.computeIfAbsent(mod) {
      linkedMapOf("id" to mod, "kind" to "module", "languageKind" to p.languageKind, "name" to p.name, "path" to p.rel, "language" to "kotlin")
    }
    val pkg = kt.packageFqName.asString()
    val unit = "kt:pkg:" + pkg.ifEmpty { "(default)" }
    packageProjects.getOrPut(pkg.ifEmpty { "(default)" }) { TreeSet() }.add(p.name)
    containers.computeIfAbsent(unit) {
      linkedMapOf(
        "id" to unit, "kind" to "package", "languageKind" to "package", "name" to pkg.ifEmpty { "(default)" },
        "path" to f.rel.substringBeforeLast('/', "."), "parent" to mod, "language" to "kotlin", "unit" to true,
      )
    }
    val file = linkedMapOf<String, Any?>(
      "id" to "kt:file:${f.rel}", "kind" to "file", "languageKind" to "file", "name" to f.abs.fileName.toString(),
      "path" to f.rel, "parent" to unit, "language" to "kotlin",
    )
    Docs.fileDoc(kt)?.let { file["doc"] = it }
    containers[file["id"] as String] = file
  }

  /** Collects the symbols that one file declares. */
  private fun collect(f: SourceFile, kt: KtFile) {
    val pkg = kt.packageFqName.asString()
    for (d in kt.declarations) declaration(d, f, pkg, null)
  }

  /** Adds one declaration and its members, as symbols. */
  private fun declaration(d: KtDeclaration, f: SourceFile, pkg: String, owner: Sym?) {
    val base = owner?.path?.let { "$it." } ?: ""
    when (d) {
      is KtClassOrObject -> {
        val name = d.name ?: return
        val (kind, lk) = classKind(d)
        val s = add(Sym(d, f, pkg, kind, lk, name, base + name, "", owner))
        (d as? KtClass)?.primaryConstructor?.let { c ->
          add(Sym(c, f, pkg, "constructor", "primary constructor", name, "${s.path}.<init>", sig(c.valueParameters), s))
          for (p in c.valueParameters) {
            if (p.hasValOrVar()) {
              val pn = p.name ?: continue
              add(Sym(p, f, pkg, "property", "property", pn, "${s.path}.$pn", "", s))
            }
          }
        }
        for (m in d.declarations) {
          when (m) {
            is KtSecondaryConstructor ->
              add(Sym(m, f, pkg, "constructor", "constructor", name, "${s.path}.<init>", sig(m.valueParameters), s))
            is KtEnumEntry -> m.name?.let { add(Sym(m, f, pkg, "constant", "enum entry", it, "${s.path}.$it", "", s)) }
            else -> declaration(m, f, pkg, s)
          }
        }
      }
      is KtNamedFunction -> {
        val name = d.name ?: return
        val recv = d.receiverTypeReference
        val path = base + (recv?.let { receiverName(it) + "." } ?: "") + name
        val kind = if (owner == null) "function" else "method"
        add(Sym(d, f, pkg, kind, if (recv != null) "extension function" else "function", name, path, sig(d.valueParameters), owner))
      }
      is KtProperty -> {
        val name = d.name ?: return
        val recv = d.receiverTypeReference
        val path = base + (recv?.let { receiverName(it) + "." } ?: "") + name
        val (kind, lk) = when {
          d.hasModifier(KtTokens.CONST_KEYWORD) -> "constant" to "constant"
          recv != null -> "property" to "extension property"
          else -> "property" to "property"
        }
        add(Sym(d, f, pkg, kind, lk, name, path, "", owner))
      }
      is KtTypeAlias -> {
        val name = d.name ?: return
        add(Sym(d, f, pkg, "type_alias", "typealias", name, base + name, "", owner))
      }
      else -> {}
    }
  }

  /** Records a symbol, and returns it. */
  private fun add(s: Sym): Sym {
    syms.add(s)
    byDecl[s.decl] = s
    s.actual = (s.decl as? KtModifierListOwner)?.hasModifier(KtTokens.ACTUAL_KEYWORD) == true
    val id = when (val d = s.decl) {
      is KtClassOrObject -> d.getClassId()
      is KtTypeAlias -> d.getClassId()
      else -> null
    }
    if (id != null && (!s.actual || id.asString() !in byClassId)) byClassId[id.asString()] = s
    return s
  }

  /** Gives a class its neutral kind and Kotlin's word for it. */
  private fun classKind(d: KtClassOrObject): Pair<String, String> {
    if (d is KtObjectDeclaration) {
      return "class" to when {
        d.isCompanion() -> "companion object"
        d.hasModifier(KtTokens.DATA_KEYWORD) -> "data object"
        else -> "object"
      }
    }
    val c = d as KtClass
    return when {
      c.isInterface() -> "interface" to when {
        c.hasModifier(KtTokens.FUN_KEYWORD) -> "fun interface"
        c.hasModifier(KtTokens.SEALED_KEYWORD) -> "sealed interface"
        else -> "interface"
      }
      c.isEnum() -> "enum" to "enum class"
      c.isAnnotation() -> "class" to "annotation class"
      c.isData() -> "class" to "data class"
      c.hasModifier(KtTokens.VALUE_KEYWORD) || c.hasModifier(KtTokens.INLINE_KEYWORD) -> "class" to "value class"
      c.hasModifier(KtTokens.SEALED_KEYWORD) -> "class" to "sealed class"
      else -> "class" to "class"
    }
  }

  /** Names an extension's receiver by its type's simple name, without type arguments and `?`. */
  private fun receiverName(t: KtTypeReference): String {
    var e = t.typeElement
    while (e is KtNullableType) e = e.innerType
    return (e as? KtUserType)?.referencedName ?: t.text.replace(Regex("\\s+"), "")
  }

  /** Builds the overload signature of a parameter list, such as `(BookId,Int)`. */
  private fun sig(params: List<KtParameter>): String =
    params.joinToString(",", "(", ")") { p ->
      val t = p.typeReference?.text?.replace(Regex("<.*>"), "")?.replace(Regex("\\s+"), "") ?: "?"
      if (p.isVarArg) "$t..." else t
    }

  /** Gives every symbol its ID: overloads add their signature, and remaining duplicates their place. */
  private fun assignIds() {
    for ((_, group) in syms.groupBy { it.unit + "#" + it.path }) {
      val overloaded = group.size > 1 && group.all { it.callable } && group.map { it.sig }.distinct().size > 1
      for (s in group) s.id = "kt:${s.pkg.ifEmpty { "(default)" }}#${s.path}${if (overloaded) s.sig else ""}"
    }
    for (s in syms) s.lines = lines(s.file, s.decl)
    for ((_, same) in syms.groupBy { it.id }) {
      if (same.size < 2) continue
      val sorted = same.sortedWith(compareBy<Sym>({ it.actual }, { it.file.rel }, { it.lines.first }))
      for (s in sorted.drop(1)) s.id += "@${s.file.rel}:${s.lines.first}"
    }
  }

  /** The PSI file of a source file of the map. */
  private fun ktFile(f: SourceFile): KtFile = session.files.getValue(f.abs)

  /** Returns the first and last line of a declaration, without its doc comment. */
  fun lines(f: SourceFile, e: PsiElement): Pair<Int, Int> {
    var start = e.textRange.startOffset
    var child = e.firstChild
    while (child != null && (child is KDoc || child is PsiComment || child is PsiWhiteSpace)) {
      child = child.nextSibling
    }
    if (child != null) start = child.textRange.startOffset
    return line(ktFile(f), start) to line(ktFile(f), e.textRange.endOffset - 1)
  }

  /** Returns the 1-based line of an offset in a file. */
  fun line(kt: KtFile, offset: Int): Int {
    val starts = lineStarts.getOrPut(kt) {
      val text = kt.text
      val out = ArrayList<Int>()
      out.add(0)
      text.forEachIndexed { i, c -> if (c == '\n') out.add(i + 1) }
      out.toIntArray()
    }
    var lo = 0
    var hi = starts.size - 1
    while (lo < hi) {
      val mid = (lo + hi + 1) / 2
      if (starts[mid] <= offset) lo = mid else hi = mid - 1
    }
    return lo + 1
  }

  /** Builds a location: `{path, line, endLine}`. */
  fun location(f: SourceFile, e: PsiElement): Map<String, Any?> {
    val (a, b) = lines(f, e)
    return linkedMapOf("path" to f.rel, "line" to a, "endLine" to b)
  }

  /** Records an edge; a repeat keeps the first line and counts. */
  fun edge(from: String, to: String, kind: String, line: Int) {
    if (from == to && kind != "calls") return
    val e = edges.getOrPut(Triple(from, to, kind)) { intArrayOf(line, 0) }
    if (line in 1 until e[0] || e[0] == 0) e[0] = line
    e[1]++
  }

  /** Records that a test uses a symbol. */
  fun test(symbolId: String, name: String, location: Map<String, Any?>) {
    val use = linkedMapOf("name" to name, "location" to location)
    tests.getOrPut(symbolId) { TreeMap() }["${location["path"]}\u0000${location["line"]}\u0000$name"] = use
  }

  /** Writes the modifiers of a declaration as written, in the style guide's order. */
  fun modifiers(d: KtElement): List<String> {
    val owner = d as? KtModifierListOwner ?: return emptyList()
    val out = MODIFIERS.filter { owner.hasModifier(it) }.map { it.value }.toMutableList()
    val mutable = (d is KtProperty && d.isVar) || (d is KtParameter && d.isMutable)
    if (mutable) out.add("var")
    return out
  }

  /** Lists the annotations of a declaration as written. */
  fun annotations(d: KtElement): List<String> =
    (d as? KtModifierListOwner)?.annotationEntries?.map { it.text.replace(Regex("\\s+"), " ") }.orEmpty()

  /** Reports whether code outside the package may use a symbol. */
  fun exported(s: Sym): Boolean {
    val d = s.decl as? KtModifierListOwner
    val parentClass = s.owner?.decl as? KtClass
    val own = when {
      s.kind == "constant" && s.languageKind == "enum entry" -> true
      parentClass?.isInterface() == true -> true
      d == null -> true
      d.hasModifier(KtTokens.PRIVATE_KEYWORD) -> false
      d.hasModifier(KtTokens.PROTECTED_KEYWORD) -> {
        val c = s.owner?.decl as? KtModifierListOwner
        c != null && (c.hasModifier(KtTokens.OPEN_KEYWORD) || c.hasModifier(KtTokens.ABSTRACT_KEYWORD) ||
          c.hasModifier(KtTokens.SEALED_KEYWORD))
      }
      else -> true
    }
    val ownerSym = s.owner
    if (s.kind == "constructor" && ownerSym != null) return own && exported(ownerSym)
    return own && (ownerSym == null || exported(ownerSym))
  }

  /** Gives a function or property without a doc the doc of the nearest member it overrides. */
  private fun inheritDocs() {
    val overrides = HashMap<String, MutableList<String>>()
    for ((k, _) in edges) if (k.third == "overrides") overrides.getOrPut(k.first) { ArrayList() }.add(k.second)
    val byId = syms.associateBy { it.id }
    fun find(id: String, seen: MutableSet<String>): Any? {
      for (t in overrides[id].orEmpty().sorted()) {
        if (!seen.add(t)) continue
        byId[t]?.extra?.get("doc")?.let { return it }
        find(t, seen)?.let { return it }
      }
      return null
    }
    for (s in syms) {
      if (s.extra["doc"] == null && overrides.containsKey(s.id)) {
        find(s.id, HashSet())?.let { s.extra["doc"] = it }
      }
    }
  }

  /** Lists the annotation entries of a file whose qualified names name a generator. */
  fun noteGenerators(kt: KtFile, entries: Collection<KtAnnotationEntry>, resolved: (KtAnnotationEntry) -> String?) {
    for (a in entries) {
      val fq = resolved(a)?.takeIf { it in GENERATORS } ?: Names.match(kt, a.typeReference?.text ?: continue, GENERATORS)
      if (fq != null && fq in GENERATORS) generators.add(fq)
    }
  }

  /** Adds an outside package that a package imports. */
  fun externalImport(unit: String, pkg: String) {
    if (pkg.isEmpty() || PLATFORM.matches(pkg) || containers.containsKey("kt:pkg:$pkg")) return
    external.getOrPut(unit) { TreeSet() }.add(pkg)
  }

  /** Builds one symbol's JSON form. */
  private fun symbolJson(s: Sym): Map<String, Any?> {
    val m = linkedMapOf<String, Any?>(
      "id" to s.id, "kind" to s.kind, "languageKind" to s.languageKind, "name" to s.name,
      "parent" to (s.owner?.id ?: "kt:file:${s.file.rel}"), "language" to "kotlin", "exported" to exported(s),
      "location" to linkedMapOf("path" to s.file.rel, "line" to s.lines.first, "endLine" to s.lines.second),
    )
    for (k in listOf("doc", "typeParams", "signature", "type", "value", "modifiers", "annotations", "satisfies")) {
      val v = s.extra[k] ?: continue
      if (v is List<*> && v.isEmpty()) continue
      m[k] = v
    }
    return m
  }

  /** Assembles the sorted document and its notes. */
  private fun document(entryPoints: List<Map<String, Any?>>): Map<String, Any?> {
    for ((unit, pkgs) in external) {
      val c = containers[unit] ?: continue
      if (pkgs.isNotEmpty()) c["externalImports"] = ArrayList(pkgs)
    }
    val edgeList = edges.entries.map { (k, v) ->
      val m = linkedMapOf<String, Any?>("from" to k.first, "to" to k.second, "kind" to k.third, "confidence" to "exact")
      if (v[0] > 0 && k.third != "imports") m["line"] = v[0]
      if (v[1] > 1 && k.third == "calls") m["count"] = v[1]
      m
    }.sortedWith(
      compareBy<Map<String, Any?>>({ it["from"] as String }, { it["kind"] as String }, { (it["line"] as Int?) ?: 0 }, { it["to"] as String })
    )
    val adapter = linkedMapOf<String, Any?>(
      "name" to "kotlin", "version" to VERSION, "language" to "kotlin", "root" to req.repoPath(req.root), "notes" to notes(),
    )
    val meta = linkedMapOf<String, Any?>(
      "schemaVersion" to 1, "tool" to linkedMapOf("name" to NAME, "version" to VERSION), "generated" to "",
      "languages" to listOf("kotlin"), "adapters" to listOf(adapter),
    )
    val doc = linkedMapOf<String, Any?>(
      "version" to 1, "meta" to meta, "containers" to containers.values.map { orderContainer(it) },
      "symbols" to syms.map(::symbolJson).sortedBy { it["id"] as String }, "edges" to edgeList,
    )
    if (entryPoints.isNotEmpty()) doc["entryPoints"] = entryPoints
    if (tests.isNotEmpty()) doc["tests"] = tests.mapValuesTo(linkedMapOf()) { ArrayList(it.value.values) }
    return doc
  }

  /** Puts a container's fields in the order that the other adapters write them. */
  private fun orderContainer(c: Map<String, Any?>): Map<String, Any?> {
    val out = linkedMapOf<String, Any?>()
    for (k in listOf("id", "kind", "languageKind", "name", "path", "parent", "language", "unit", "doc", "externalImports")) {
      c[k]?.let { out[k] = it }
    }
    return out
  }

  /** Lists the limits, then what this run met. */
  private fun notes(): List<String> {
    val notes = ArrayList(LIMITS)
    if (unresolved > 0) {
      notes += "The session could not resolve $unresolved names; give the project's dependencies with the option " +
        "classpath or classpathFile to see edges to them."
    }
    if (generators.isNotEmpty()) {
      notes += "Compiler plugins and annotation processors stay off, so the members that these annotations generate " +
        "do not appear: ${generators.joinToString(", ")}."
    }
    val split = packageProjects.filter { it.value.size > 1 }.map { "${it.key} (${it.value.joinToString(", ")})" }
    if (split.isNotEmpty()) {
      notes += "These packages span two or more projects; each sits under the project of its first file: " +
        "${split.joinToString("; ")}."
    }
    if (layout.skippedSets.isNotEmpty()) {
      notes += "These source sets of other platforms than the JVM stay out: " +
        layout.skippedSets.entries.joinToString("; ") { "${it.key} (${it.value.joinToString(", ")})" } + "."
    }
    if (expectActual > 0) {
      notes += "$expectActual actual declarations link to their expect declarations with implements edges."
    }
    if (syntaxErrors.isNotEmpty()) {
      notes += "These files hold syntax errors, so parts of them may be missing: ${syntaxErrors.joinToString(", ")}."
    }
    return notes
  }
}
