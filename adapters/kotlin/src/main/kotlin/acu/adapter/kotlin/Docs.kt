// Builds the data format's docs: KDoc comments in the format markdown, with
// their block tags in the doc's fields, and the comment at the top of a file
// in the format plain.

package acu.adapter.kotlin

import com.intellij.psi.PsiComment
import org.jetbrains.kotlin.kdoc.psi.api.KDoc
import org.jetbrains.kotlin.psi.KtDeclaration
import org.jetbrains.kotlin.psi.KtFile
import org.jetbrains.kotlin.psi.KtImportList
import org.jetbrains.kotlin.psi.KtPackageDirective

/**
 * One KDoc comment, split into its body and its block tags.
 *
 * @property raw the comment as written, without comment markers
 * @property body the Markdown before the first block tag
 * @property tags the block tags in order: the name without `@`, the subject
 *   (for `@param`, `@property`, `@throws`, `@see` and `@sample`), and the text
 */
class KDocText(val raw: String, val body: String, val tags: List<Triple<String, String, String>>) {
  /** Splits comments. */
  companion object {
    /** The tags whose first word names a subject. */
    private val SUBJECT = setOf("param", "property", "throws", "exception", "see", "sample")

    /** Splits the text of one `/** … */` comment. */
    fun of(comment: String): KDocText {
      val lines = comment.removePrefix("/**").removeSuffix("*/").split("\n").map { line ->
        val t = line.trimStart()
        when {
          t.startsWith("*") -> t.removePrefix("*").removePrefix(" ")
          else -> line.trim()
        }
      }.toMutableList()
      while (lines.isNotEmpty() && lines.first().isBlank()) lines.removeAt(0)
      while (lines.isNotEmpty() && lines.last().isBlank()) lines.removeAt(lines.size - 1)
      val raw = lines.joinToString("\n").trimEnd()
      val body = StringBuilder()
      val tags = ArrayList<Triple<String, String, String>>()
      var tag: String? = null
      var subject = ""
      val text = StringBuilder()
      var fenced = false
      fun flush() {
        // A tag's text continues on indented lines; the indent carries no meaning.
        tag?.let { tags.add(Triple(it, subject, text.lines().joinToString("\n") { l -> l.trim() }.trim())) }
        text.setLength(0)
      }
      for (line in lines) {
        if (line.trimStart().startsWith("```") || line.trimStart().startsWith("~~~")) fenced = !fenced
        val m = if (fenced) null else Regex("^@(\\w+)\\s*(.*)$").matchEntire(line.trimStart())
        if (m != null) {
          flush()
          tag = m.groupValues[1]
          var rest = m.groupValues[2]
          subject = ""
          if (tag in SUBJECT) {
            subject = rest.substringBefore(' ').trim().removePrefix("[").removeSuffix("]")
            rest = if (rest.contains(' ')) rest.substringAfter(' ') else ""
          }
          text.append(rest).append('\n')
        } else if (tag != null) {
          text.append(line).append('\n')
        } else {
          body.append(line).append('\n')
        }
      }
      flush()
      return KDocText(raw, body.toString().trim('\n'), tags)
    }
  }
}

/**
 * Builds docs for one declaration.
 *
 * @property link maps a KDoc link's target to a symbol ID of the map, or null
 * @property sample maps a `@sample` target to the sample's code, or null
 */
class Docs(private val link: (String) -> String?, private val sample: (String) -> String?) {
  /** The Markdown converter, with this declaration's links. */
  private val md = Markdown(link)

  /**
   * Builds the doc of a KDoc text.
   *
   * @param typeParams the names of the declaration's type parameters, for `@param <T>`
   * @return the doc, or null when the comment holds nothing
   */
  fun of(k: KDocText, typeParams: Set<String>): MutableMap<String, Any?>? = build(k.raw, k.body, k.tags, typeParams)

  /** Builds the doc of a body text with its tags, such as the text of an `@property` tag. */
  fun build(
    raw: String,
    body: String,
    tags: List<Triple<String, String, String>>,
    typeParams: Set<String>,
  ): MutableMap<String, Any?>? {
    if (raw.isBlank()) return null
    val description = md.blocks(body)
    val doc = linkedMapOf<String, Any?>("raw" to raw, "format" to "markdown")
    doc["summary"] = summary(description)
    doc["description"] = description
    val params = linkedMapOf<String, Any?>()
    val tparams = linkedMapOf<String, Any?>()
    val throws = ArrayList<Any?>()
    val examples = ArrayList<Any?>()
    val see = ArrayList<Any?>()
    val other = ArrayList<Any?>()
    for ((name, subject, text) in tags) {
      val t = md.inline(text)
      when (name) {
        "param" -> if (subject in typeParams) tparams[subject] = t else params[subject] = t
        "receiver" -> params["this"] = t
        "return" -> doc["returns"] = t
        "throws", "exception" -> throws.add(linkedMapOf("type" to subject, "text" to t))
        "see" -> see.add(md.inline("[$subject]" + if (t.isEmpty()) "" else " $text"))
        "since" -> doc["since"] = text.trim()
        "deprecated" -> doc["deprecated"] = t
        "sample" -> examples.add(linkedMapOf("title" to subject, "code" to (sample(subject) ?: subject), "language" to "kotlin"))
        "property", "constructor" -> {}
        else -> other.add(linkedMapOf("name" to name, "text" to t))
      }
    }
    if (params.isNotEmpty()) doc["params"] = params
    if (tparams.isNotEmpty()) doc["typeParams"] = tparams
    if (throws.isNotEmpty()) doc["throws"] = throws
    if (examples.isNotEmpty()) doc["examples"] = examples
    if (see.isNotEmpty()) doc["seeAlso"] = see
    if (other.isNotEmpty()) doc["tags"] = other
    return doc
  }

  /** Builds docs that need no declaration. */
  companion object {
    /** Takes the first sentence of the first paragraph, in the inline subset. */
    fun summary(blocks: List<Map<String, Any?>>): String {
      val first = blocks.firstOrNull() ?: return ""
      if (first["type"] != "paragraph") return ""
      return firstSentence(first["text"] as String)
    }

    /** Cuts an inline text after its first sentence: a `.`, `!` or `?` before a space, outside code and links. */
    fun firstSentence(s: String): String {
      var code = false
      var depth = 0
      var i = 0
      while (i < s.length) {
        val c = s[i]
        when {
          c == '\\' -> i++
          c == '`' -> code = !code
          !code && c == '[' -> depth++
          !code && c == ']' -> depth--
          !code && depth == 0 && c in ".!?" && (i + 1 == s.length || s[i + 1] == ' ') -> return s.substring(0, i + 1)
        }
        i++
      }
      return s
    }

    /** Reports whether a comment holds a licence header, which documents no code. */
    fun isLicence(text: String): Boolean =
      text.startsWith("Copyright") || text.startsWith("SPDX-License-Identifier") ||
        text.contains("Licensed under") || text.contains("license that can be found in the LICENSE file")

    /**
     * Builds a file's doc from the first comment above its package clause, its
     * imports and its first declaration, apart from a licence header.
     */
    fun fileDoc(file: KtFile): Map<String, Any?>? {
      var child = file.firstChild
      while (child != null) {
        if (child is KtDeclaration) break
        if (child !is KDoc && child !is PsiComment || child is KtPackageDirective || child is KtImportList) {
          child = child.nextSibling
          continue
        }
        var comment = child.text
        if (comment.startsWith("//")) {
          // Consecutive line comments, with no blank line between, form one comment.
          var next = child.nextSibling
          while (next != null && next.text.count { it == '\n' } <= 1 && next.text.isBlank() &&
            next.nextSibling is PsiComment && next.nextSibling.text.startsWith("//")) {
            comment += "\n" + next.nextSibling.text
            next = next.nextSibling.nextSibling
          }
          child = next
        } else {
          child = child.nextSibling
        }
        val text = plain(comment)
        if (text.isEmpty() || isLicence(text)) continue
        val paragraphs = text.split(Regex("\n\\s*\n")).map { it.replace(Regex("\\s+"), " ").trim() }.filter { it.isNotEmpty() }
        val blocks = paragraphs.map { linkedMapOf<String, Any?>("type" to "paragraph", "text" to escape(it)) }
        return linkedMapOf(
          "raw" to text,
          "format" to "plain",
          "summary" to firstSentence(escape(paragraphs.first())),
          "description" to blocks,
        )
      }
      return null
    }

    /** Strips the markers of a block or line comment. */
    private fun plain(comment: String): String {
      val lines = if (comment.startsWith("//")) {
        comment.lines().map { it.trimStart().removePrefix("//").removePrefix(" ") }
      } else {
        comment.removePrefix("/**").removePrefix("/*").removeSuffix("*/").lines().map {
          val t = it.trimStart()
          if (t.startsWith("*")) t.removePrefix("*").removePrefix(" ") else it.trim()
        }
      }
      return lines.joinToString("\n").trim()
    }
  }
}
