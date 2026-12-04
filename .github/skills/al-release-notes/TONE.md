**Reader.** People who deploy, operate or build on Assemblyline, inside and outside CCCS, deciding whether and how to upgrade.

**Standard.** Follow Keep a Changelog 1.1.0: write for humans, group changes by type, make breaking changes obvious, and never dump commit logs.

**Each entry**
- Start with a **bold component label** of three words or fewer that names the part of Assemblyline affected, as a reader would know it: *Identification*, *UI*, *File uploads*, *Service base*, *MCP server*, *API*, *Configuration*.
- Follow it with one plain sentence about what changed **for the user**, in 25 words or fewer.
- Do not start with "Added" or "Fixed". The section heading already says that.
- Use present-tense description of the new state: "PDFs are streamed from disk…", "Uploads are sent in chunks…".
- Use no marketing words (*exciting, powerful, seamless, robust, enhanced*). Use Canadian spelling.
- When a library, package or tool is replaced, name the old one and its replacement as the source gives them: "`<old>` is replaced by `<new>`". Do not write "replaced with current equivalents". If the source does not name them, say only what it supports and set `confidence: "low"`.

**Highlights** (the "What's Changed" list)
- Write 2–4 short outcome summaries of 12 words or fewer, saying what the release means for the reader.
- A highlight is not a copy of a body entry: do not repeat or lightly reword the entry it cites. Leave the detail and the component label to the body entry.
- A highlight still says only what its cited PRs support.

**Sections**
- **Added:** new features, settings, endpoints or file types.
- **Changed:** changes to existing behaviour, performance changes and dependency updates.
- **Deprecated:** features that still work but will be removed. Say what to use instead.
- **Removed:** features that are gone. Say what to use instead.
- **Fixed:** bugs fixed.
- **Security:** vulnerabilities fixed, and hardening. Say briefly what was fixed, based on the evidence you quote (e.g. "fixes path containment in OpenAPI handling"), not just "includes security fixes". Include a CVE ID when the source gives one. Never describe exploit detail.
- **Action required:** only for things operators must do when upgrading, each stated as an instruction.

**Skip, with a reason:** CI and pipeline changes, test-only changes, refactors with no behaviour change, internal tooling, and typo-only documentation changes.

**Never include:** ticket keys, internal hostnames or paths, branch names, or staff names. Never include anything not supported by the PR, its linked issues or its changed files.

**Examples**
- ✅ `**Identification:** PDFs are streamed from disk during specialized identification.`
- ✅ `**File uploads:** Uploads are sent in chunks instead of all at once.`
- ✅ Highlight `Large PDFs are identified without loading them into memory.` for the body entry `**Identification:** PDFs are streamed from disk during specialized identification.`
- ❌ Highlight `PDFs are streamed from disk during specialized identification.` (a copy of the body entry)
- ❌ `**Dependencies:** Python packages are replaced with current equivalents.` (does not name what was replaced)
- ❌ `Added improved upload handling for a seamless experience.` (starts with "Added", no label, marketing)
- ❌ `**Backend:** Merged AL-131 streaming work.` (ticket key, internal phrasing)
