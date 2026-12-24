//! The Luau adapter of Atlas Carries Us: reads Luau code with the parser
//! that Moonwave uses, follows a Rojo project's instance tree through
//! `require`, reads Moonwave doc comments with Moonwave's own extractor, and
//! writes the data format of `docs/schema.md`.
//!
//! [`extract::run`] does the work; `main.rs` reads the request and writes the
//! document. `docs/adapters/luau.md` records the decisions and the limits.

pub mod attach;
pub mod comments;
pub mod declare;
pub mod docs;
pub mod extract;
pub mod glob;
pub mod program;
pub mod request;
pub mod resolve;
pub mod rojo;
pub mod schema;
