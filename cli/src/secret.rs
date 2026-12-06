//! The session secret of `acu serve` and `acu studio` (issues #42 and
//! #50). acu makes a random token at start and prints an address that
//! holds it. A page address with the token gets a redirect whose fragment
//! holds a one-time code. The viewer trades the code once for the session
//! value at `POST /api/session`, keeps the value in the browser's local
//! storage, and sends it in the header [`SESSION_HEADER`]. An MCP client
//! sends the token as a bearer token. Every call to `/api/` and `/mcp` must
//! carry one of them, so another process or user on the computer cannot
//! send calls to the server.
//!
//! acu sets no cookie. A browser sends a cookie of `127.0.0.1` to every
//! port of it, so another local server could read a cookie and replay it.
//! Local storage and the fragment stay with one origin, and so with one
//! port. The session value differs from the token, so it opens `/api/`
//! only, never `/mcp`.

use std::sync::Mutex;
use std::time::{Duration, Instant};

use axum::http::{header, HeaderMap};

/// The environment variable that fixes the token, so an MCP client's config
/// stays valid after a restart.
pub const ENV: &str = "ACU_TOKEN";

/// The query parameter that carries the token in the printed address.
pub const QUERY: &str = "token";

/// The header that carries the session value on each call of the viewer.
pub const SESSION_HEADER: &str = "x-acu-session";

/// The name in the redirect's fragment that carries the one-time code, as
/// in `#acu=<code>`.
pub const FRAGMENT: &str = "acu";

/// How long a one-time code stays good after acu makes it.
pub const CODE_TTL: Duration = Duration::from_secs(120);

/// The most one-time codes that wait at once; a new code beyond this
/// pushes out the oldest.
pub const MAX_CODES: usize = 16;

/// The fewest characters that a token from [`ENV`] may hold.
pub const MIN_LEN: usize = 32;

/// The most characters that a token from [`ENV`] may hold.
pub const MAX_LEN: usize = 512;

/// One server's token and session value.
#[derive(Clone)]
pub struct Secret {
    /// The token: 64 hex digits, or the value of [`ENV`].
    token: String,
    /// The session value: 64 random hex digits, made at each start.
    session: String,
}

impl std::fmt::Debug for Secret {
    /// Writes the type without the values, so no log shows them by accident.
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("Secret(..)")
    }
}

impl Secret {
    /// Makes a token and a session value, each from 32 random bytes of the
    /// operating system.
    pub fn random() -> Result<Secret, String> {
        Ok(Secret {
            token: random_hex()?,
            session: random_hex()?,
        })
    }

    /// Makes the secret from the value of [`ENV`] that `main` read: a
    /// value that [`Secret::parse`] accepts fixes the token; an empty or
    /// missing value gives a random token.
    pub fn from_value(got: Result<String, std::env::VarError>) -> Result<Secret, String> {
        match got {
            Ok(v) if !v.is_empty() => Secret::parse(&v),
            Ok(_) | Err(std::env::VarError::NotPresent) => Secret::random(),
            Err(std::env::VarError::NotUnicode(_)) => Err(format!(
                "{ENV} holds bytes that form no text; fix it, or unset it to get a random token"
            )),
        }
    }

    /// Checks a token that a person chose: [`MIN_LEN`] to [`MAX_LEN`]
    /// characters, each a letter, a digit, `-`, `.`, `_` or `~`. Those
    /// characters need no escape in an address. The session value stays
    /// random.
    pub fn parse(v: &str) -> Result<Secret, String> {
        let ok_char = |c: char| c.is_ascii_alphanumeric() || matches!(c, '-' | '.' | '_' | '~');
        if !(MIN_LEN..=MAX_LEN).contains(&v.len()) || !v.chars().all(ok_char) {
            return Err(format!(
                "{ENV} must hold {MIN_LEN} to {MAX_LEN} characters, each a letter, a digit, '-', '.', '_' or '~'; fix it, or unset it to get a random token"
            ));
        }
        Ok(Secret {
            token: v.to_string(),
            session: random_hex()?,
        })
    }

    /// Makes a secret with a known token and session value, for tests.
    #[cfg(test)]
    pub fn fixed(token: &str, session: &str) -> Secret {
        Secret {
            token: token.to_string(),
            session: session.to_string(),
        }
    }

    /// Returns the token, for the printed address.
    pub fn token(&self) -> &str {
        &self.token
    }

    /// Returns the session value, for the answer of `POST /api/session`.
    pub fn session(&self) -> &str {
        &self.session
    }

    /// Says whether `given` equals the token. The time taken depends on the
    /// lengths only, not on where the two first differ.
    pub fn matches(&self, given: &str) -> bool {
        same(self.token.as_bytes(), given.as_bytes())
    }

    /// Says whether a request may reach the API: it carries the session
    /// value in [`SESSION_HEADER`], or the token as
    /// `Authorization: Bearer <token>`. A cookie counts for nothing.
    pub fn admits(&self, headers: &HeaderMap) -> bool {
        let in_header = headers
            .get_all(SESSION_HEADER)
            .iter()
            .filter_map(|v| v.to_str().ok())
            .any(|v| same(self.session.as_bytes(), v.trim().as_bytes()));
        in_header || self.admits_bearer(headers)
    }

    /// Says whether a request carries the token as
    /// `Authorization: Bearer <token>`. The MCP server takes only this
    /// form, as the MCP specification asks, so the session value never
    /// opens it.
    pub fn admits_bearer(&self, headers: &HeaderMap) -> bool {
        bearers(headers).any(|t| self.matches(t))
    }
}

/// The one-time codes that wait for a trade at `POST /api/session`. Each
/// code works once and for [`CODE_TTL`] at most, so an address that the
/// browser's history keeps opens nothing later.
#[derive(Default)]
pub struct Codes(Mutex<Vec<(String, Instant)>>);

impl Codes {
    /// Makes a new code from 32 random bytes and keeps it until a trade,
    /// its expiry, or [`MAX_CODES`] newer codes.
    pub fn issue(&self) -> Result<String, String> {
        self.issue_at(Instant::now())
    }

    /// Makes a new code as [`Codes::issue`] does, with `now` as the time.
    fn issue_at(&self, now: Instant) -> Result<String, String> {
        let code = random_hex()?;
        let mut v = self.0.lock().unwrap_or_else(|e| e.into_inner());
        v.retain(|(_, made)| now.saturating_duration_since(*made) < CODE_TTL);
        if v.len() >= MAX_CODES {
            v.remove(0);
        }
        v.push((code.clone(), now));
        Ok(code)
    }

    /// Says whether `given` names a code that waits and has not expired,
    /// and removes that code, so a second trade with it fails.
    pub fn redeem(&self, given: &str) -> bool {
        self.redeem_at(given, Instant::now())
    }

    /// Trades a code as [`Codes::redeem`] does, with `now` as the time.
    fn redeem_at(&self, given: &str, now: Instant) -> bool {
        let mut v = self.0.lock().unwrap_or_else(|e| e.into_inner());
        v.retain(|(_, made)| now.saturating_duration_since(*made) < CODE_TTL);
        match v
            .iter()
            .position(|(c, _)| same(c.as_bytes(), given.as_bytes()))
        {
            Some(i) => {
                v.remove(i);
                true
            }
            None => false,
        }
    }
}

/// Makes 32 random bytes of the operating system, written as 64 hex digits.
fn random_hex() -> Result<String, String> {
    let mut bytes = [0u8; 32];
    getrandom::fill(&mut bytes).map_err(|e| {
        format!("the system gave no random bytes for the session secret ({e}); try again, or check the system's random source")
    })?;
    Ok(bytes.iter().map(|b| format!("{b:02x}")).collect())
}

/// Lists the bearer tokens in a request's `Authorization` headers.
pub fn bearers(headers: &HeaderMap) -> impl Iterator<Item = &str> {
    headers
        .get_all(header::AUTHORIZATION)
        .iter()
        .filter_map(|v| v.to_str().ok())
        .filter_map(|v| v.trim().split_once(' '))
        .filter(|(scheme, _)| scheme.eq_ignore_ascii_case("bearer"))
        .map(|(_, t)| t.trim())
}

/// Compares two byte strings in a time that depends on their lengths only.
fn same(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let diff = a.iter().zip(b).fold(0u8, |acc, (x, y)| acc | (x ^ y));
    std::hint::black_box(diff) == 0
}

/// Splits a query string into the token, when it holds one, and the rest of
/// the query, without the token. The token's value comes percent-decoded,
/// so a tool that writes `~` as `%7E` still matches; the last `token`
/// parameter counts.
pub fn take_token(query: &str) -> (Option<String>, String) {
    let mut token = None;
    let mut rest = Vec::new();
    for pair in query.split('&').filter(|p| !p.is_empty()) {
        match pair.split_once('=') {
            Some((QUERY, v)) => token = Some(percent_decode(v)),
            None if pair == QUERY => token = Some(String::new()),
            _ => rest.push(pair),
        }
    }
    (token, rest.join("&"))
}

/// Decodes `%XX` sequences in a query value; other bytes stay as they
/// stand, and bytes that form no text turn into replacement characters.
fn percent_decode(v: &str) -> String {
    let b = v.as_bytes();
    let mut out = Vec::with_capacity(b.len());
    let mut i = 0;
    while i < b.len() {
        let hex = |c: u8| (c as char).to_digit(16);
        if b[i] == b'%' && i + 2 < b.len() {
            if let (Some(h), Some(l)) = (hex(b[i + 1]), hex(b[i + 2])) {
                out.push((h * 16 + l) as u8);
                i += 3;
                continue;
            }
        }
        out.push(b[i]);
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

#[cfg(test)]
pub mod tests {
    use super::*;
    use axum::http::HeaderValue;

    /// A token of the allowed form, for tests.
    pub const TEST: &str = "0123456789abcdef0123456789abcdef";

    /// The session value of every test secret.
    pub const SESSION: &str = "fedcba9876543210fedcba9876543210";

    #[test]
    fn a_random_secret_holds_two_different_values_of_64_hex_digits() {
        let a = Secret::random().unwrap();
        let b = Secret::random().unwrap();
        assert_eq!(a.token().len(), 64);
        assert!(a.token().chars().all(|c| c.is_ascii_hexdigit()));
        assert_ne!(a.token(), b.token());
        assert_ne!(a.token(), a.session());
        assert_eq!(a.session().len(), 64);
        assert_eq!(format!("{a:?}"), "Secret(..)");
    }

    #[test]
    fn a_chosen_token_needs_the_safe_form_and_keeps_a_random_session_value() {
        let s = Secret::parse(TEST).unwrap();
        assert_eq!(s.token(), TEST);
        assert_eq!(s.session().len(), 64);
        assert_ne!(s.session(), TEST);
        assert!(Secret::parse("a-b.c_d~e".repeat(4).as_str()).is_ok());
        assert!(Secret::parse("short").is_err());
        assert!(Secret::parse(&"x".repeat(MAX_LEN + 1)).is_err());
        assert!(Secret::parse(&format!("{TEST};x=y")).is_err());
        assert!(Secret::parse(&format!("{TEST} ")).is_err());
        assert!(Secret::parse(&format!("{TEST}é")).is_err());
    }

    #[test]
    fn the_variable_fixes_the_token_and_an_empty_one_counts_as_unset() {
        use std::env::VarError;
        assert_eq!(Secret::from_value(Ok(TEST.into())).unwrap().token(), TEST);
        assert_eq!(
            Secret::from_value(Ok(String::new())).unwrap().token().len(),
            64
        );
        assert_eq!(
            Secret::from_value(Err(VarError::NotPresent))
                .unwrap()
                .token()
                .len(),
            64
        );
        assert!(Secret::from_value(Ok("short".into())).is_err());
        assert!(Secret::from_value(Err(VarError::NotUnicode("x".into()))).is_err());
    }

    #[test]
    fn matching_needs_the_whole_token() {
        let s = Secret::fixed(TEST, SESSION);
        assert!(s.matches(TEST));
        assert!(!s.matches(&TEST[1..]));
        assert!(!s.matches(&format!("{TEST}0")));
        assert!(!s.matches(""));
        assert!(!s.matches(&TEST.replace('0', "1")));
    }

    /// Makes headers that hold one header with one value.
    fn with(name: &str, v: &str) -> HeaderMap {
        let mut h = HeaderMap::new();
        h.insert(
            header::HeaderName::from_bytes(name.as_bytes()).unwrap(),
            HeaderValue::from_str(v).unwrap(),
        );
        h
    }

    #[test]
    fn the_api_takes_the_session_header_or_the_bearer_token() {
        let s = Secret::fixed(TEST, SESSION);
        assert!(!s.admits(&HeaderMap::new()));
        assert!(s.admits(&with(SESSION_HEADER, SESSION)));
        // The token in the session header does not count: it holds its own value.
        assert!(!s.admits(&with(SESSION_HEADER, TEST)));
        assert!(!s.admits(&with(SESSION_HEADER, &SESSION[1..])));
        // A cookie with the session value counts for nothing (issue #50).
        assert!(!s.admits(&with("cookie", &format!("acu-token-4321={SESSION}"))));
        let mut h = with(SESSION_HEADER, "wrong");
        h.append(SESSION_HEADER, HeaderValue::from_static(SESSION));
        assert!(s.admits(&h));
        assert!(s.admits(&with("authorization", &format!("Bearer {TEST}"))));
        assert!(s.admits(&with("authorization", &format!("bearer  {TEST}"))));
        assert!(!s.admits(&with("authorization", &format!("Basic {TEST}"))));
        assert!(!s.admits(&with("authorization", "Bearer")));
        assert!(!s.admits(&with("authorization", &format!("Bearer {SESSION}"))));
    }

    #[test]
    fn mcp_takes_the_bearer_token_only() {
        let s = Secret::fixed(TEST, SESSION);
        let mut h = with(SESSION_HEADER, SESSION);
        assert!(!s.admits_bearer(&h));
        h.insert(
            header::AUTHORIZATION,
            HeaderValue::from_str(&format!("Bearer {TEST}")).unwrap(),
        );
        assert!(s.admits_bearer(&h));
    }

    #[test]
    fn a_code_trades_once_and_only_before_it_expires() {
        let codes = Codes::default();
        let a = codes.issue().unwrap();
        let b = codes.issue().unwrap();
        assert_eq!(a.len(), 64);
        assert_ne!(a, b);
        assert!(!codes.redeem("wrong"));
        assert!(!codes.redeem(""));
        assert!(codes.redeem(&a));
        assert!(!codes.redeem(&a));
        assert!(codes.redeem(&b));
        // A code past its time trades for nothing.
        let then = Instant::now();
        let old = codes.issue_at(then).unwrap();
        assert!(!codes.redeem_at(&old, then + CODE_TTL));
        let fresh = codes.issue_at(then).unwrap();
        assert!(codes.redeem_at(&fresh, then + CODE_TTL - Duration::from_secs(1)));
    }

    #[test]
    fn new_codes_push_out_the_oldest_beyond_the_limit() {
        let codes = Codes::default();
        let first = codes.issue().unwrap();
        let rest: Vec<String> = (0..MAX_CODES).map(|_| codes.issue().unwrap()).collect();
        assert!(!codes.redeem(&first));
        assert!(rest.iter().all(|c| codes.redeem(c)));
    }

    #[test]
    fn the_query_gives_up_the_token_and_keeps_the_rest() {
        let t = |q: &str| take_token(q);
        assert_eq!(t(""), (None, String::new()));
        assert_eq!(t("token=abc"), (Some("abc".into()), String::new()));
        assert_eq!(
            t("a=1&token=abc&b=2"),
            (Some("abc".into()), "a=1&b=2".to_string())
        );
        assert_eq!(t("token"), (Some(String::new()), String::new()));
        assert_eq!(t("tokens=1"), (None, "tokens=1".to_string()));
        // The last token counts; percent escapes decode.
        assert_eq!(t("token=a&token=b").0.as_deref(), Some("b"));
        assert_eq!(t("token=a%7Eb%7e").0.as_deref(), Some("a~b~"));
        assert_eq!(t("token=50%").0.as_deref(), Some("50%"));
        assert_eq!(t("token=%4").0.as_deref(), Some("%4"));
        assert_eq!(t("token=%zz").0.as_deref(), Some("%zz"));
    }
}
