# Users, roles, categories, tags

Niagara 4.15, proven on a bench station 2026-12-09 unless marked.

## Rights

Rights are given per **category**: a component carries a category mask, a role grants rights per category index,
a user has roles. A new station has the categories User (index 1, the station root's) and Admin (index 2, the
services).

```python
cat = nbog.category('Operators', 3)          # -> /Services/CategoryService
role = nbog.role('Operator', '1=r;3=ri')     # -> /Services/RoleService
usr = nbog.user('op1', 'Operator')           # -> /Services/UserService, without a password nobody can log in as it yet
folder = nbog.Folder('Plant'); folder.cat = nbog.cat_mask(3)    # the folder and what is under it: category 3
```

Load each with `nweb.py apply <bog> /Services/CategoryService` (and so on); `apply` carries the mask.

- Permissions map `index=rights;...`: operator rights `r w i` (read, write, invoke), admin rights `R W I`. The admin
  role is `super`.
- Category mask: BOG attribute `c` (BOX key `c`), hex, category N in bit N-1 (`1` User, `2` Admin, `4` index 3,
  `cat_mask(1, 3)` = `5`). A component without a mask inherits its parent's. Mask `0` is refused ("No leading zero
  allowed"): leave `c` out. Read masks back: `bql / "select slotPath, categoryMask from baja:Folder"`.
- **Every role needs `1=r`** (read on the root's category): without it the user logs in, the landing page is 404
  and every call fails with ` < r`.
- Refusals name what is missing: `r < i` = has read, needs invoke. A refused property write gives an empty error.
  The audit history names the user.
- A generated user has no password and cannot log in ("The user's password needs to be set"): the safe default.
  A password is set by a person, or over BOX (sync set `authenticator/password` as `baja:Password`, through a
  process that never prints it); never in a BOG. A second change within a day is refused, also by the admin
  ("Please wait 1 day between password changes"): for a test, remove the user and add it again.
- Disable: `set <user>/enabled false` (login then ends at `/login?auth=fail`), or `remove` it.
- A BOX set on a slot that holds a component replaces the component (new handle, its children lost). Changing an
  existing component's mask in place: **untested**.

## Tags

Direct tags are dynamic slots named `<namespace>:<name>` (`hs$3atemp` in a BOG). A marker tag is a `baja:Marker`
without a value (a value `""` is refused: "Unable to process request").

```python
nbog.tag(pt, 'hs:temp')                 # marker
nbog.tag(pt, 'site:room', 'R201')       # with a value
```

- The namespace need not be in a tag dictionary.
- Query with NEQL as an ord: `nweb.py get "/ord?station:|slot:/|neql:hs:temp and site:room='R201'|view:file:ITableToCsv"`
  lists the matching ords. Implied tags work (`n:point`, `n:type='control:NumericWritable'`). A `select` part is
  ignored; `neql:<pred> select ...` gives HTTP 400. BQL does not take a tag as a column or in `where` (seen).
- **untested**: hierarchies, the Haystack dictionary (not installed on the bench).
