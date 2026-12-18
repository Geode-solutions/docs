# Vease

The reference of the Vease controller, to drive the Vease app from another program:

- the `vease` Python client, which installs, launches and drives Vease;
- the HTTP routes of the controller, which the client calls.

## Install

```bash
pip install vease
python -m vease install  # the Vease release this package drives
```

## Example

```python
from vease import Vease

# Starts Vease, and closes it at the end of the block
with Vease.launch() as vease:
    ...
```
