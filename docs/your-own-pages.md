# Pages of your own

A folder in the workspace can add a page to the menu of the application. The page can display any information on the computer, such as a report
from another program, and can run Python code when it needs to.

```
workspace/
  pages/
    my-report/
      index.html      the page, with its title in <title>
      page.py         optional, the Python part
```

The name of the folder can have lower case letters, digits and hyphens. The page appears in the menu after the application is reloaded. Other files
in the folder, such as `style.css` or `script.js`, can be used by the page. A page in the folder `monitor` is not added to the menu. It is shown at the
end of the Monitor page.

## The Python part

The function `answer` in `page.py` receives the workspace, the name of a request and its values. It returns anything that can be written as
JSON.

```python
def answer(workspace, call, args):
    if call == "largest":
        rows = sorted(workspace.results(), key=lambda r: -r["net"])
        return [[r["key"], r["net"]] for r in rows[:args["count"]]]
    raise ValueError("unknown request")
```

The page sends a request to `/api/page` and receives the result as `answer`:

```html
<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>My report</title>
<body style="color:#efe4cd"><ul id="list"></ul>
<script>
fetch('/api/page', {
  method: 'POST', headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ page: 'my-report', call: 'largest', args: { count: 5 } })
}).then(r => r.json()).then(r => r.answer.forEach(row => {
  const item = document.createElement('li');
  item.textContent = row[0] + ': ' + row[1];
  document.getElementById('list').append(item);
}));
</script></body></html>
```

A `ValueError` is returned as an error message. The file is loaded again when it changes, so the application does not need to be restarted.

## Safety

`page.py` is a program that runs with the permissions of the user, in the same way as a strategy file. Only add pages that you wrote or have
read. The application does not send `page.py` to the browser, and only pages on the same computer can call it.
