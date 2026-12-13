import modal

app = modal.App("vi-cloud-image-access")


@app.function(image=modal.Image.from_id("im-REPLACE-WITH-YOUR-IMAGE-ID"), timeout=30)
def check():
    from pathlib import Path

    return Path("/opt/vkd3d-proton-3.2/COMMIT.txt").read_text().strip()


@app.local_entrypoint()
def main():
    print("Runtime vkd3d-proton commit:", check.remote())
