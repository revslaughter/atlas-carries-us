// Matches slash-separated paths against the glob patterns of a request.
// `**` matches any number of folders, `*` any run of characters inside one
// name, and `?` one character. The other adapters follow the same rules.

/// Reports whether a path matches any of the patterns.
func matchesAny(_ path: String, _ patterns: [String]) -> Bool {
  patterns.contains { globMatch(Array($0.utf8), 0, Array(path.utf8), 0) }
}

/// Reports whether the pattern from `p` matches the whole path from `s`.
private func globMatch(_ pat: [UInt8], _ p: Int, _ str: [UInt8], _ s: Int) -> Bool {
  let slash = UInt8(ascii: "/")
  let star = UInt8(ascii: "*")
  if p == pat.count { return s == str.count }
  if pat[p] == star && p + 1 < pat.count && pat[p + 1] == star {
    // `**/` matches nothing or any folders; `/**` at the end matches the
    // folder itself or anything in it; another `**` matches anything.
    if p + 2 < pat.count && pat[p + 2] == slash {
      if globMatch(pat, p + 3, str, s) { return true }
      var i = s
      while i < str.count {
        if str[i] == slash && globMatch(pat, p + 3, str, i + 1) { return true }
        i += 1
      }
      return false
    }
    var i = s
    while i <= str.count {
      if globMatch(pat, p + 2, str, i) { return true }
      i += 1
    }
    return false
  }
  if pat[p] == slash && p + 3 == pat.count && pat[p + 1] == star && pat[p + 2] == star {
    return s == str.count || (str[s] == slash)
  }
  if pat[p] == star {
    var i = s
    while true {
      if globMatch(pat, p + 1, str, i) { return true }
      if i == str.count || str[i] == slash { return false }
      i += 1
    }
  }
  guard s < str.count else { return false }
  if pat[p] == UInt8(ascii: "?") {
    return str[s] != slash && globMatch(pat, p + 1, str, s + 1)
  }
  return pat[p] == str[s] && globMatch(pat, p + 1, str, s + 1)
}
