"""Replace the identity signing key without signing anybody out.

    python tools/rotate_keys.py            (dry run: says what it would do)
    python tools/rotate_keys.py --apply    step 1: new key made; the old one is kept as credentials/identity_signing.key.old;
                                           config/identity_public.pem now holds BOTH public keys; the service signs with the new key
    (copy config/identity_public.pem to every application: tools/enable_sso.py --app <app> --root <folder> --apply, restart each)
    python tools/rotate_keys.py --retire-old --apply     step 2, after every application has the new file: the old key is dropped
                                                         from config/identity_public.pem (and its private part is moved to _to_delete/)

Applications verify against every key in the file they hold, so during the overlap both old and new identities are accepted.
Restart the identity service after step 1 so that it signs with the new key. Private keys are never printed."""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from identity import crypto  # noqa: E402
from identity.config import load_settings  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None)
    ap.add_argument("--retire-old", action="store_true")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    s = load_settings(a.config)
    keyp, oldp, pubp = s.path(s.key_path), s.path(s.key_path) + ".old", s.path("config/identity_public.pem")
    if not os.path.exists(keyp):
        print("There is no signing key yet (run tools/provision.py).", file=sys.stderr)
        return 2
    if a.retire_old:
        print(("APPLY" if a.apply else "DRY RUN") + ": drop the old public key from config/identity_public.pem and retire the old private key")
        if not os.path.exists(oldp):
            print("There is no old key: nothing to retire.")
            return 0
        if a.apply:
            cur = crypto.public_pem(crypto.load_or_create_private_key(keyp))
            open(pubp, "w").write(cur)
            bk = os.path.join(os.path.dirname(oldp), "_to_delete")
            os.makedirs(bk, exist_ok=True)
            shutil.move(oldp, os.path.join(bk, "identity_signing.key.retired_" + time.strftime("%Y%m%d_%H%M%S")))
            print("Done. Only the new public key is published now.")
        else:
            print("Nothing changed. Add --apply.")
        return 0
    print(("APPLY" if a.apply else "DRY RUN") + ": make a new signing key; keep the old one for the overlap; publish both public keys")
    if os.path.exists(oldp):
        print("A rotation is already in progress (credentials/identity_signing.key.old exists). Finish it with --retire-old first.", file=sys.stderr)
        return 2
    if not a.apply:
        print("Nothing changed. Add --apply.")
        return 0
    old = crypto.load_or_create_private_key(keyp)
    shutil.copy2(keyp, oldp)
    os.remove(keyp)
    new = crypto.load_or_create_private_key(keyp)                    # creates a fresh key at the same path
    open(pubp, "w").write(crypto.public_pem(new) + crypto.public_pem(old))
    print("Done. config/identity_public.pem holds the new and the old public key. Copy it to every application, restart them, "
          "restart the identity service, then run --retire-old.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
