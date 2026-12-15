# Video Fetch implementation plan

Video Fetch 1.0.0.0 is live as a free Microsoft Store app, andremunay.com/video-fetch links to the Store listing, and a notarized Mac app for Apple silicon (version 1.1.1.0) downloads from andremunay.com. For the public release, a visitor goes from the Software section of andremunay.com to the free Microsoft Store listing, installs Video Fetch, pastes a link and opens the saved video. GitHub hosts the source. Microsoft signs and distributes the certified MSIX and delivers updates. [Release behavior and sample sources](docs/product.md) · [Microsoft Store distribution](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/choose-distribution-path)

The public film example throughout the steps is *Big Buck Bunny* © 2008 Blender Foundation, www.bigbuckbunny.org, licensed under CC BY 3.0. Keep the credits when sharing the complete film. [Credit instructions](https://peach.blender.org/about/) · [License](https://creativecommons.org/licenses/by/3.0/)

Each step's scope, verification and evidence are in its file under [docs/plan](docs/plan).

## Active steps

- [Step 13 — Ship a built-in Chromium in the Mac app](docs/plan/step-13.md) — blocked on Chromium redistribution terms
- [Step 15 — Download from eleven more popular video sites](docs/plan/step-15.md) — implemented; pending owner checks
- [Step 14 — Verify the first update and ongoing support](docs/plan/step-14.md) — planned; waits on Steps 13 (blocked) and 15

## Implemented steps

- [Step 1 — Save the HTML dump and discover static media](docs/plan/step-1.md)
- [Step 2 — Discover media requested by a scripted player](docs/plan/step-2.md)
- [Step 3 — Download the selected video at the best available quality](docs/plan/step-3.md)
- [Step 4 — Show progress in a Windows window](docs/plan/step-4.md)
- [Step 5 — Filter likely ads during video discovery](docs/plan/step-5.md)
- [Step 6 — Prepare the open-source release and reserve the Store identity](docs/plan/step-6.md)
- [Step 7 — Build a self-contained Windows MSIX](docs/plan/step-7.md)
- [Step 8 — Make the first download understandable and accessible](docs/plan/step-8.md)
- [Step 9 — Verify the packaged first run on clean Windows](docs/plan/step-9.md)
- [Step 10 — Certify and publish the free Microsoft Store app](docs/plan/step-10.md)
- [Step 11 — Publish the source and launch on andremunay.com](docs/plan/step-11.md)
- [Step 12 — Release a notarized macOS app for Apple silicon](docs/plan/step-12.md)
