# Add-ons

CScratch loads declarative JSON add-ons from this folder and from
`~/.cscratch/addons` at startup. Add-ons can add C++ statement blocks to the
palette without installing Python code. A malformed add-on is skipped with a
warning; other add-ons continue loading.

Create a JSON file such as:

```json
{
  "id": "helpers",
  "colors": {
    "Helpers": "#546E7A"
  },
  "blocks": [
    {
      "kind": "log",
      "title": "Log value",
      "category": "Helpers",
      "fields": {
        "value": "\"hello\""
      },
      "cpp": "std::cout << {value} << std::endl;"
    }
  ]
}
```

Block kinds are namespaced as `addon_<id>_<kind>`. The `cpp` string is a
Python-style format template whose placeholders must match declared fields.
The generated C++ runs with the project, so only install add-ons you trust.
