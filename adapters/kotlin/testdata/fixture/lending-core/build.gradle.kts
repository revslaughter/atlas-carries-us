// The lending rules, for the JVM and the browser.
plugins { kotlin("multiplatform") }

kotlin {
  jvm()
  js { browser() }
}
