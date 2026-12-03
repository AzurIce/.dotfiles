# AGENTS.md


## 本地工作目录约定

项目目录一般存放于 `$CODE_DIR` 下，`$CODE_DIR/_repos` 用于存放参考用仓库（一般仅用于本地查阅）。

如果任何目录存在 AGENTS.local.md 请优先阅读并遵循其中的内容。

## 命名与表述

- 永远在版本语义没有被真正定义过的时候不用 v1/v2/v3 之类的称呼指代设计或实现的
  版本。只能用什么就用什么：日期（"2026-09-03 之前的实现"）、commit hash、或
  具体的特征描述。v 几的称呼只有在项目明确定义了版本号体系时才可用。

## 有关 /tmp

当剩余空间不足 20GiB 时，优先对 /tmp 下的内容进行清理。

## 有关 Nix

当需要运行某种工具而系统没有时，如果改系统有 nix，可以查询 nixpkgs 直接 通过
`nix run nixpkgs:xxx` 或者 `nix shell nixpkgs#xxx -c xxx` 来执行。

配置环境时优先在对应项目的 `flake.nix` 中配置，禁止使用 `nix profile`。

## 文档规范

在做文档修改或整理时，永远不要使用历史沿革性表述（Log 性质的文档除外），尽可能
保持简明与高信息密度，保证精准、高效。

## 离屏 Chromium / 截图

在宿主机上运行 `Xvfb` 时，必须显式指定高位 display（例如 `:99`；已占用时另选），不要用不指定 display 的 `Xvfb -displayfd …`。在 Hyprland 禁用 XWayland 抽象套接字的会话中，自动选屏会尝试 `:0`，可能覆盖并在退出时删除桌面正在用的 `/tmp/.X11-unix/X0`。必须自动选屏时，隔离 `/tmp` 和网络命名空间，不要与桌面共享 X11 套接字。

Hyprland 下 `WAYLAND_DISPLAY` 一直在环境里，Chromium 默认 `--ozone-platform-hint=auto`，
只设 `DISPLAY=:99` 不会走 Xvfb——窗口会直接弹到当前桌面。跑离屏截图必须同时做三件事：

```bash
Xvfb :99 -screen 0 1440x1600x24 -nolisten tcp &
env -u WAYLAND_DISPLAY -u EGL_PLATFORM DISPLAY=:99 \
  chromium --ozone-platform=x11 --class=capture-chromium ...
```

- `--ozone-platform=x11` 是关键的兜底：即使 `WAYLAND_DISPLAY` 没清掉也不会连到桌面。
- `--class=capture-chromium` 配合 Hyprland 的 `capture-chromium-hide` 规则，万一连上了也只进
  `special:capture`，不占工作区。
- WebGPU 预览不能用 `--headless`（画布空白），必须 Xvfb + 非 headless，加
  `--enable-unsafe-webgpu --enable-features=Vulkan --use-angle=vulkan`。

## 资源约束

本机 32 核但内存有限（~29GB），跑 cargo 测试/基准（尤其含 wgpu、bevy 等重依赖
的工作区）时必须限制并行度，防止内存爆炸。注意 `-j` 与 `--test-threads` 是两个
不同阶段的开关：

- **编译期**：`cargo test -jN` / `cargo bench -jN` 只限制 rustc 编译并行度
  （见 cargo 文档：--jobs affects the building of the test executable but does
  not affect how many threads are used when running the tests）。
- **测试运行期**：libtest harness 默认按 CPU 核数（32）开线程执行测试，必须另加
  `-- --test-threads=N` 才生效。
- **criterion bench**（`harness = false`）：不走 libtest，bench target 串行执行、
  criterion 内部基本单线程，`cargo bench -jN` 即可。

推荐写法：

```bash
cargo test -j8 -- --test-threads=4
cargo bench -j8
```

## Git 工作流偏好

用户会在功能分支上周期性 `git reset`（soft/mixed）回 main，以便在编辑器里查看
整批改动与 main 的差异。这不是否定工作内容。

- commit 保持**正常粒度**即可；除非用户明确要求合并，否则不要 squash 成单 commit。
- commit 前可以 `git reset --soft` 恢复到 reset 前的最后一次提交，让新提交接回
  原有历史：紧随 reset 之后是 `git reset --soft ORIG_HEAD`。注意 `HEAD@{0}` 是
  当前位置本身（对它 soft reset 是 no-op），要找的是 reset 前那条提交，从
  `git reflog` 里看（`HEAD@{1}` 起）。
