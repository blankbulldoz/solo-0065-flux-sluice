import os
from tempfile import NamedTemporaryFile


def replace_bytes(path, content):
    with NamedTemporaryFile(dir=path.parent, prefix=".incoming-", delete=False) as temporary:
        temp_path = path.parent / os.path.basename(temporary.name)
        try:
            temporary.write(content)
            temporary.flush()
            os.fsync(temporary.fileno())
        except BaseException:
            temp_path.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)
