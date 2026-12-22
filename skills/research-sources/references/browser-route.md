# Browser route

Some sites block a runtime's direct page reads but show the page to the user's
own signed-in browser. Reddit is one: Claude cannot reliably read a Reddit page
directly (web fetch, Defuddle and `curl` are often refused), even when the
user's browser can display it.

## Choosing the route

1. Read the optional `## Browser route` section of the knowledge profile body.
   It describes the user's route in plain language: a command, a runtime tool,
   or delegation to another agent or runtime. Follow it as written. The browser
   it names may be on another machine; never assume it runs where this skill
   runs. When the route is a shell command, quote the URL so no shell can
   expand it: in single quotes, and escaped again with `printf %q` when another
   machine's shell runs the command (as over `ssh`).
2. Without a declared route, try this runtime's own direct read first; a
   runtime other than Claude may be able to read the page. Only when this
   runtime is blocked too, tell the user that the page could not be read
   directly and offer the ways forward that apply: declare a route with
   `hippocampus-set-up`, or, when this runtime is Claude, run this skill in
   Codex. Continue with the outcome below while they decide.

## What counts as a read

A declared route is a way to try, not proof of access. A page counts as read
only when the route returned the requested page's own content. Each of these
leaves the page unread:

- no route is declared, or the declared tool or command is not available;
- permission is denied;
- the command or delegation fails;
- the output is empty;
- the output is a login wall, a block or verification page, or another page.

For an unread page, state the reason, use the search result snippets you have
and label them **snippet-only**. With no snippets, say the source could not be
read. Never attribute a claim to a post or comment you did not see.

## Reporting

For each source, report how it was obtained: the page itself (and through which
route), snippet-only with the reason, or unread with the reason. A copy found
elsewhere is cited as that copy, not as the original. Where the skill keeps an
Evidence Record, record the same.
