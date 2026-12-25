# RefLint in Word Web

## Local setup

Install Python 3.11 or newer, Docker Desktop and mkcert. Extract the package into a writable folder. Open a terminal in that folder and run these commands once, following your team's certificate policy.

```text
python3 -c "from pathlib import Path; Path('addin/certs').mkdir(exist_ok=True)"
mkcert -install
mkcert -cert-file addin/certs/localhost.pem -key-file addin/certs/localhost-key.pem localhost 127.0.0.1
```

On Windows use `py -3.11` in place of `python3`. Start Docker Desktop and double-click **Start Word RefLint.command** on macOS or **Start Word RefLint.cmd** on Windows. Keep the terminal open. The first launch downloads dependencies and the CRF image. Check [RefLint health](https://localhost:8765/health) in the same browser as Word. If the certificate fails, check local trust and restart the browser. If the port is busy, close the existing service or reuse the running RefLint instance.

Use a review copy. In Word, open **Home → Add-ins → More Add-ins → My Add-ins → Manage My Add-ins → Upload My Add-in**. Choose `addin/manifest.xml`. Repeat this step if the browser loses the installation. For the separate browser workspace, use **Start RefLint**. Start deep learning manually with `docker compose up -d deep` if needed.

1. In **Scan settings**, choose **RefLint + GROBID CRF**. If Docker is unavailable, choose **RefLint · Local**. Check the parser with `docker compose ps` and `docker compose logs crf`.
2. **Crossref off** means the scan uses local rules without Crossref lookups. Enable printed DOI verification to compare publication records. Enable title search to check missing DOIs. These options send identifiers or eligible titles to Crossref.
3. Select **Scan references**. Keep automatic punctuation off for the first review if you want to inspect every edit. **Incomplete** means a scan failed. Retry before marking those entries reviewed.
4. In **Focus**, compare the original and proposed text. Check the source and select the field-specific apply button. In **Table**, select changes and use **Review batch** to approve them together.
5. Check the journal italics and DOI destination in Word. Rescan to confirm the accepted corrections have cleared. Review unresolved identities separately. Save the Word document as well as the local review progress.

## Demo and timing

The browser workspace accepts standard DOCX files. For a document with linked objects, open a review copy in Word and use the add-in. If a replacement crosses different Word styles, the browser flags it for manual review. Check the original formatting before applying it in Word.

After an approved edit, keep the pane open. **Revert last edit** restores the previous reference text, formatting and links when RefLint can verify the saved Word content. A later edit replaces that recovery point. If the reference has changed, review it manually. **Clear RefLint markup** removes highlights only.

Use a review copy with a title ending in a period before a known journal. Check the proposed comma and journal italics, apply the edits, and rescan. With Crossref enabled, demonstrate a verified locator or author correction. Record scan time, total editor time, accepted edits, manual edits, external lookups and incorrect suggestions. Compare with a manual review of equivalent material.
