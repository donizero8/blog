#!/bin/sh
# Run from the repository root with the updated web container running.
set -eu
chrome=${CHROME_BIN:-"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

docker compose exec -T web python manage.py shell -c '
from blog.forms import AuthorAdminForm
print(AuthorAdminForm()["photo"])
' > "$tmp/photo.html"
printf '<script src="file://%s/blog/static/blog/admin/profile-image.js"></script>\n' "$PWD" >> "$tmp/photo.html"
cat >> "$tmp/photo.html" <<'HTML'
<script>
document.addEventListener("DOMContentLoaded", () => {
  // Keep virtual time from jumping to the deadline while Chrome encodes the canvas.
  const timer = setInterval(() => {}, 1);
  const input = document.querySelector("#id_photo");
  const dialog = document.querySelector("dialog");
  const source = document.createElement("canvas");
  const choose = () => source.toBlob(blob => {
    const transfer = new DataTransfer();
    transfer.items.add(new File([blob], "foto.png", {type: "image/png"}));
    input.files = transfer.files;
    input.dispatchEvent(new Event("change"));
  });
  let cancelled = false;
  new MutationObserver(async () => {
    if (!dialog.open) {
      const file = input.files[0];
      if (file?.type !== "image/jpeg") return;
      const image = await createImageBitmap(file);
      if (image.width === 416 && image.height === 416) {
        clearInterval(timer);
        document.body.textContent = "PASS";
      }
      return;
    }
    if (!cancelled) {
      dialog.querySelector("[data-profile-crop-cancel]").click();
      if (input.files.length) throw Error("Cancel did not clear the file");
      cancelled = true;
      choose();
    } else {
      dialog.querySelector("[data-profile-crop-apply]").click();
    }
  }).observe(dialog, {attributes: true, attributeFilter: ["open"]});
  choose();
});
</script>
HTML
"$chrome" --headless --user-data-dir="$tmp/chrome" --virtual-time-budget=60000 \
  --dump-dom "file://$tmp/photo.html" | tee "$tmp/result" | grep -F '<body>PASS</body>' || { head -c 700 "$tmp/result"; exit 1; }
