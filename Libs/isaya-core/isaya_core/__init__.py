"""isaya-core: the shared library every iSaya app uses (folder rules, data formats, look).

API = (major, minor). Apps state the API they need and stop at startup when the major differs
or the minor is too low. Removing or renaming something is a major change; adding is a minor one.
"""
API = (1, 12)
