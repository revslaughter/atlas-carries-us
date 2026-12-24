// Finds the tests of one test file (JUnit, kotlin.test, TestNG and Kotest)
// and records each symbol of the map that a test's body names.

package acu.adapter.kotlin

import com.intellij.psi.PsiElement
import com.intellij.psi.util.PsiTreeUtil
import org.jetbrains.kotlin.analysis.api.KaSession
import org.jetbrains.kotlin.analysis.api.types.KaClassType
import org.jetbrains.kotlin.analysis.api.types.type
import org.jetbrains.kotlin.lexer.KtTokens
import org.jetbrains.kotlin.psi.KtBinaryExpression
import org.jetbrains.kotlin.psi.KtBlockExpression
import org.jetbrains.kotlin.psi.KtCallExpression
import org.jetbrains.kotlin.psi.KtClassOrObject
import org.jetbrains.kotlin.psi.KtFile
import org.jetbrains.kotlin.psi.KtLambdaExpression
import org.jetbrains.kotlin.psi.KtNameReferenceExpression
import org.jetbrains.kotlin.psi.KtNamedFunction
import org.jetbrains.kotlin.psi.KtReferenceExpression
import org.jetbrains.kotlin.psi.KtStringTemplateExpression
import org.jetbrains.kotlin.psi.KtSuperTypeCallEntry
import org.jetbrains.kotlin.psi.KtTreeVisitorVoid

/**
 * Finds the tests of one file.
 *
 * @property s the analysis session of the file
 * @property ex the run's extractor
 * @property f the test file
 * @property kt the file's syntax tree
 */
class Tests(private val s: KaSession, private val ex: Extractor, private val f: SourceFile, private val kt: KtFile) {
  /** The annotations that mark a test function. */
  private companion object {
    /** Test annotations of JUnit 4, 5 and 6, TestNG, kotlin.test and Kotest's AnnotationSpec. */
    val TEST =
      setOf(
        "org.junit.Test",
        "org.junit.jupiter.api.Test",
        "org.junit.jupiter.params.ParameterizedTest",
        "org.junit.jupiter.api.RepeatedTest",
        "org.junit.jupiter.api.TestFactory",
        "org.junit.jupiter.api.TestTemplate",
        "org.testng.annotations.Test",
        "kotlin.test.Test",
        "io.kotest.core.spec.style.AnnotationSpec.Test",
      )

    /** TestNG's test annotation, which on a class makes each public function a test. */
    const val TESTNG = "org.testng.annotations.Test"

    /** Kotest's spec styles. */
    val SPECS =
      listOf(
        "FunSpec", "StringSpec", "DescribeSpec", "ShouldSpec", "BehaviorSpec", "FreeSpec", "WordSpec", "FeatureSpec",
        "ExpectSpec", "AnnotationSpec",
      ).map { "io.kotest.core.spec.style.$it" }.toSet()

    /** The words of Kotest's styles that open a test or a container of tests. */
    val WORDS =
      setOf(
        "test", "context", "describe", "it", "should", "given", "Given", "when", "When", "then", "Then", "and", "And",
        "feature", "scenario", "expect", "xtest", "xcontext", "xdescribe", "xit", "xshould", "xgiven", "xGiven",
        "xwhen", "xWhen", "xthen", "xThen", "xfeature", "xscenario", "xexpect",
      )
  }

  /** Resolves symbols to the map. */
  private val r = Resolve(s, ex)

  /** Finds every test of the file. */
  fun run() {
    for (c in PsiTreeUtil.collectElementsOfType(kt, KtClassOrObject::class.java)) {
      if (c.isLocal) continue
      val name = className(c)
      val style = spec(c)
      val testng = c.annotationEntries.any { r.annotation(it, setOf(TESTNG)) == TESTNG }
      for (fn in c.declarations.filterIsInstance<KtNamedFunction>()) {
        val annotated = fn.annotationEntries.any { r.annotation(it, TEST) != null } ||
          (style == "io.kotest.core.spec.style.AnnotationSpec" &&
            fn.annotationEntries.any { it.shortName?.asString() == "Test" })
        val public = !fn.hasModifier(KtTokens.PRIVATE_KEYWORD) && !fn.hasModifier(KtTokens.PROTECTED_KEYWORD) &&
          !fn.hasModifier(KtTokens.INTERNAL_KEYWORD)
        if (annotated || (testng && public)) {
          record(listOf(fn.valueParameterList, fn.bodyExpression), "$name.${fn.name}", ex.location(f, fn))
        }
      }
      if (style != null && style != "io.kotest.core.spec.style.AnnotationSpec") {
        val roots = ArrayList<PsiElement>()
        for (e in c.superTypeListEntries.filterIsInstance<KtSuperTypeCallEntry>()) {
          e.valueArguments.mapNotNull { it.getArgumentExpression() as? KtLambdaExpression }.forEach { roots.add(it) }
          e.lambdaArguments.mapNotNull { it.getLambdaExpression() }.forEach { roots.add(it) }
        }
        c.getAnonymousInitializers().forEach { it.body?.let(roots::add) }
        for (root in roots) kotest(root, listOf(name))
      }
    }
  }

  /** Joins a class's name with the classes around it. */
  private fun className(c: KtClassOrObject): String {
    val names = ArrayList<String>()
    var x: KtClassOrObject? = c
    while (x != null) {
      names.add(0, x.name ?: "<anonymous>")
      x = PsiTreeUtil.getParentOfType(x, KtClassOrObject::class.java)
    }
    return names.joinToString(".")
  }

  /** Returns the Kotest style that a class extends, by resolved type or by the file's imports, or null. */
  private fun spec(c: KtClassOrObject): String? =
    with(s) {
      for (e in c.superTypeListEntries) {
        val tr = e.typeReference ?: continue
        val fq = (tr.type as? KaClassType)?.classId?.asSingleFqName()?.asString()
        if (fq != null) {
          if (fq in SPECS) return fq
          continue
        }
        Names.match(kt, tr.text, SPECS)?.let { return it }
      }
      return null
    }

  /** Finds Kotest's tests and containers under an element; the innermost count as tests. */
  private fun kotest(root: PsiElement, path: List<String>) {
    for (node in nodes(root)) {
      val (title, lambda, call) = node
      val inner = path + title
      if (nodes(lambda).isEmpty()) {
        record(listOf(lambda), inner.joinToString(" > "), ex.location(f, call))
      } else {
        kotest(lambda, inner)
      }
    }
  }

  /** Lists the Kotest nodes directly under an element, not inside another node. */
  private fun nodes(root: PsiElement): List<Triple<String, KtLambdaExpression, PsiElement>> {
    val out = ArrayList<Triple<String, KtLambdaExpression, PsiElement>>()
    fun visit(e: PsiElement) {
      val n = node(e)
      if (n != null && e !== root) {
        out.add(n)
        return
      }
      var c = e.firstChild
      while (c != null) {
        visit(c)
        c = c.nextSibling
      }
    }
    if (root is KtLambdaExpression) root.bodyExpression?.let(::visit) else if (root is KtBlockExpression) visit(root) else visit(root)
    return out
  }

  /** Reads one Kotest node: its title, its lambda and the element that opens it; null for other code. */
  private fun node(e: PsiElement): Triple<String, KtLambdaExpression, PsiElement>? {
    when (e) {
      is KtCallExpression -> {
        val lambda = e.lambdaArguments.lastOrNull()?.getLambdaExpression()
          ?: e.valueArguments.lastOrNull()?.getArgumentExpression() as? KtLambdaExpression
          ?: return null
        val callee = e.calleeExpression
        if (callee is KtStringTemplateExpression) return Triple(literal(callee), lambda, e)
        val name = (callee as? KtNameReferenceExpression)?.getReferencedName() ?: return null
        if (name !in WORDS) return null
        val title = e.valueArguments.firstOrNull()?.getArgumentExpression() as? KtStringTemplateExpression ?: return null
        return Triple(literal(title), lambda, e)
      }
      is KtBinaryExpression -> {
        val left = e.left as? KtStringTemplateExpression ?: return null
        val right = e.right as? KtLambdaExpression ?: return null
        val op = e.operationReference.getReferencedName()
        if (op != "-" && op !in WORDS) return null
        return Triple(literal(left), right, e)
      }
      else -> return null
    }
  }

  /** Records each symbol of the map that some code names, against a test. */
  private fun record(roots: List<PsiElement?>, name: String, location: Map<String, Any?>): Unit =
    with(s) {
      val ids = sortedSetOf<String>()
      for (root in roots) {
        root ?: continue
        root.accept(object : KtTreeVisitorVoid() {
          override fun visitReferenceExpression(expression: KtReferenceExpression) {
            super.visitReferenceExpression(expression)
            for (t in r.targets(expression)) ids.add(t.id)
          }
        })
      }
      for (id in ids) ex.test(id, name, location)
    }
}
