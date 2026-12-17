// The doc of the Java adapter's one package.

/**
 * Reads Java code with javac and writes an Atlas Carries Us document.
 *
 * <p>{@link acu.adapter.java.Main} reads a protocol-1 request, {@link
 * acu.adapter.java.Projects} finds the projects and files, {@link
 * acu.adapter.java.Compile} runs javac's parse and analyze steps, and {@link
 * acu.adapter.java.Extractor} turns the trees into containers, symbols,
 * edges, tests and entry points. docs/adapters/java.md records the
 * decisions and the limits.
 */
package acu.adapter.java;
