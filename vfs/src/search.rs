use std::ffi::OsString;
use std::fs::File;
use std::io::{self, BufRead, BufReader, BufWriter, Write};
use std::path::Path;
use std::process::Command;

use anyhow::{Context, Result, bail, ensure};
use serde_json::Value;

use crate::catalog_budget::CatalogBudget;
use crate::tree::{DESCRIPTION, Entry, FRONTMATTER, NAME, NAMESPACES, ROOT, Tree, URI};

const USAGE: &str = "Usage: search [--tools] [--resources] [--skills] [--] QUERY\n\
       search --semantic [--tools] [--limit N] [--min-score SCORE] [--] QUERY\n\
The default matches a case-insensitive literal substring in names and descriptions.\n\
Semantic search ranks tools by relevance (default 3, maximum 50).\n\
Print matching paths relative to the mount root.";

const ROW: &str = "#[";

fn attr<'a>(entry: &'a Entry, name: &str) -> Option<&'a str> {
    std::str::from_utf8(entry.attrs.get(name)?).ok()
}

fn write_row(
    script: &mut dyn Write,
    path: &str,
    namespace: &str,
    entry: &Entry,
    budget: &CatalogBudget,
) -> Result<()> {
    let uri = attr(entry, URI);
    let mut name = attr(entry, NAME);
    let mut description = attr(entry, DESCRIPTION);
    let mut displayed = path.rsplit('/').next().unwrap_or(path);
    let frontmatter;
    match namespace {
        "tools" if name.is_none() => return Ok(()),
        "resources" => {
            let Some(uri) = uri else {
                return Ok(());
            };
            name = name.or(Some(uri));
        }
        "skills" => {
            let Some(skill_root) = uri.and_then(|uri| uri.strip_suffix("/SKILL.md")) else {
                return Ok(());
            };
            frontmatter = entry
                .attrs
                .get(FRONTMATTER)
                .map(|json| serde_json::from_slice::<Value>(json))
                .transpose()?;
            let skill = frontmatter.as_ref().unwrap_or(&Value::Null);
            name = skill["name"]
                .as_str()
                .or_else(|| skill_root.rsplit('/').next());
            description = skill["description"].as_str().or(description);
            if let Some((parent, _)) = path.rsplit_once('/') {
                displayed = parent.rsplit('/').next().unwrap_or(parent);
            }
        }
        _ => {}
    }
    let extra = [name.filter(|name| *name != displayed), description];
    // Bound the temporary lowercase strings as well as the serialized index.
    let source_bytes = displayed.len() + extra.iter().flatten().map(|v| v.len()).sum::<usize>();
    ensure!(
        source_bytes <= budget.remaining(),
        "catalog exceeds mount byte limit"
    );
    let mut searchable = displayed.to_lowercase();
    for value in extra.into_iter().flatten() {
        searchable.push('\0');
        searchable.push_str(&value.to_lowercase());
    }
    script.write_all(b"#")?;
    serde_json::to_writer(&mut *script, &(path, searchable))?;
    script.write_all(b"\n")?;
    Ok(())
}

/// Generate one executable with a catalog snapshot in shell comments after exec.
pub(crate) fn script(executable: &Path, tree: &Tree, budget: &CatalogBudget) -> Result<Vec<u8>> {
    crate::tool::quoted_len(
        executable.as_os_str().as_encoded_bytes(),
        budget.remaining(),
    )
    .context("catalog exceeds mount byte limit")?;
    let mut header = b"#!/bin/bash\n# Search mounted MCP names and descriptions. Run with --help for usage.\nexec ".to_vec();
    crate::tool::shell_word(&mut header, executable.as_os_str().as_encoded_bytes());
    header.extend_from_slice(b" search \"$0\" \"$@\"\n\n# Catalog snapshot\n");
    budget.write_bytes(|out| {
        out.write_all(&header)?;
        let root = tree.node(ROOT).context("missing mount root")?;
        for namespace in NAMESPACES {
            let Some(dir) = root.child(namespace).and_then(|ino| tree.node(ino)) else {
                continue;
            };
            let mut path = namespace.to_owned();
            // Reuse the path buffer, even when the catalog contains deep hierarchies.
            let mut stack = vec![(path.len(), dir.children.iter())];
            while let Some((prefix, children)) = stack.last_mut() {
                let Some((name, ino)) = children.next() else {
                    stack.pop();
                    continue;
                };
                let node = tree.node(*ino).context("missing catalog node")?;
                path.truncate(*prefix);
                path.push('/');
                path.push_str(name);
                write_row(out, &path, namespace, &node.entry, budget)?;
                if !node.children.is_empty() {
                    stack.push((path.len(), node.children.iter()));
                }
            }
        }
        Ok(())
    })
}

pub fn run(script: &Path, args: &[OsString]) -> Result<bool> {
    let mut scopes = [false; NAMESPACES.len()];
    let mut query = None;
    let mut semantic = false;
    let mut limit = None;
    let mut min_score = None;
    let mut options = true;
    let mut args = args.iter();
    while let Some(arg) = args.next() {
        let arg = arg.to_str().context("search arguments must be UTF-8")?;
        if options {
            match arg {
                "-h" | "--help" => {
                    println!("{USAGE}");
                    return Ok(true);
                }
                "--" => {
                    options = false;
                    continue;
                }
                "--semantic" => {
                    semantic = true;
                    continue;
                }
                "--limit" => {
                    let n = args
                        .next()
                        .and_then(|s| s.to_str())
                        .and_then(|s| s.parse::<u8>().ok());
                    limit = Some(
                        n.filter(|n| (1..=50).contains(n))
                            .context("--limit expects 1 to 50")?,
                    );
                    continue;
                }
                "--min-score" => {
                    let score = args
                        .next()
                        .and_then(|s| s.to_str())
                        .and_then(|s| s.parse::<f64>().ok());
                    min_score = Some(
                        score
                            .filter(|s| (-1.0..=1.0).contains(s))
                            .context("--min-score expects a number from -1 to 1")?,
                    );
                    continue;
                }
                _ => {}
            }
            if let Some(flag) = arg.strip_prefix("--")
                && let Some(scope) = NAMESPACES.iter().position(|name| *name == flag)
            {
                scopes[scope] = true;
                continue;
            }
            if arg.starts_with('-') {
                bail!("unknown search option {arg}\n{USAGE}");
            }
        }
        ensure!(query.replace(arg).is_none(), "{USAGE}");
    }
    let query = query.filter(|query| !query.is_empty()).context(USAGE)?;
    if semantic {
        ensure!(
            !NAMESPACES
                .iter()
                .zip(scopes)
                .any(|(name, enabled)| enabled && *name != "tools"),
            "--semantic supports tool search only"
        );
        let python = std::env::var_os("MCPFS_SEMANTIC_PYTHON").unwrap_or_else(|| "python3".into());
        let mut ranker = Command::new(python);
        ranker
            .args(["-I", "-c", include_str!("semantic_search.py"), "--"])
            .arg(script)
            .arg(limit.unwrap_or(3).to_string())
            .arg(query);
        if let Some(score) = min_score {
            ranker.arg(score.to_string());
        }
        return Ok(ranker
            .status()
            .context("starting semantic search Python interpreter")?
            .success());
    }
    ensure!(
        limit.is_none() && min_score.is_none(),
        "--limit and --min-score require --semantic"
    );
    let query = query.to_lowercase();
    let mut catalog = BufReader::new(File::open(script).context("opening mounted search script")?);
    let mut out = BufWriter::new(io::stdout().lock());
    if !scopes.contains(&true) {
        scopes.fill(true);
    }
    let mut line = String::new();
    while catalog.read_line(&mut line)? != 0 {
        if line.starts_with(ROW) {
            let (path, searchable): (String, String) =
                serde_json::from_str(&line[1..]).context("invalid mounted search catalog")?;
            let namespace = path.split('/').next().unwrap_or_default();
            if NAMESPACES
                .iter()
                .zip(scopes)
                .any(|(name, enabled)| *name == namespace && enabled)
                && searchable.contains(&query)
            {
                writeln!(out, "{path}")?;
            }
        }
        line.clear();
    }
    out.flush()?;
    Ok(true)
}
