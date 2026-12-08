# Share / install blurb

Copy-paste for forums, Discord, Reddit, etc.

---

**Steam Reclaim** finds leftover Steam Proton prefixes and shader caches on Linux and deletes only what you confirm.

**Install (Flatpak bundle):**

1. Download the `.flatpak` from  
   https://github.com/Mathoholic/steam-reclaim/releases/latest
2. Run:

```bash
flatpak remote-add --user --if-not-exists flathub \
  https://dl.flathub.org/repo/flathub.flatpakrepo
flatpak install --user ./io.github.Mathoholic.steam-reclaim.flatpak
flatpak run io.github.Mathoholic.steam-reclaim
```

Quit Steam before deleting prefixes. Feedback and issues welcome on the GitHub repo.

---

Pin the latest GitHub Release after publishing so the green “latest” button stays obvious on the repo page.
