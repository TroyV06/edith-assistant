# Learning React through tracker-react.html

A React rebuild of the plain-JavaScript `tracker.html`. Comparing the two files side by side is the
quickest way to see what React changes. Run `python3 job_scout.py serve`, then open http://127.0.0.1:8890/react

## The 6 ideas, and where each one is in the code

| Idea | In one line | Where |
|---|---|---|
| **Components** | The UI is split into functions that return markup | `Stats`, `AddForm`, `AppCard`, `App` |
| **Props** | Data passed *down* from parent to child, like function arguments | `<${AppCard} app=${a} ... />` |
| **State** (`useState`) | Data that changes; when it changes, React re-draws the screen for you | `const [apps, setApps] = useState([])` |
| **Effects** (`useEffect`) | Code that runs after drawing, e.g. loading data from the server | the `/tracker/list` fetch, with `[]` = run once |
| **Lifting state up** | The parent owns the data; children call a function to change it | `App` owns `apps` and passes `onChange=${save}` |
| **Derived data** (`useMemo`) | Values calculated from state (filtered list), not stored separately | `shown` |

## Why it's better than the plain version

In `tracker.html` every change means manually rebuilding HTML strings (`innerHTML = ...`). In React you only
change **state**, and React works out what on screen needs updating. This scales much better as an app grows.

## Interview answers you can give

- *"What's the difference between props and state?"* Props come from the parent and are read-only. State
  belongs to the component and changes over time.
- *"Why `setApps(prev => ...)` instead of `setApps(apps...)`?"* The functional form always uses the latest
  state, which avoids bugs when updates happen close together.
- *"What does the `[]` in `useEffect` do?"* It's the dependency list. Empty means run once after the first
  render; `[filter]` would re-run whenever `filter` changes.

## Practice tasks (do these yourself, in order)

1. Add a **"Next step"** text field to `AddForm` and send it as `next`.
2. Add a **delete button** to `AppCard` (the API accepts `{id, delete: true}`).
3. Make a new `<${Empty} />` component for the "Nothing here yet" message.
4. Sort by company name when a "Sort A–Z" chip is clicked (hint: new state + `useMemo`).
