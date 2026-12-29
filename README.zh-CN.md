# poly-fit

**只用 30 个多边形，能留住多少画面？**

[**在线演示 ↗**](https://rusching.github.io/poly-fit/) · [算法原理](#算法原理) · [本地运行](#本地运行) · [English](README.md)

poly-fit 用少量纯色多边形逼近一张图像。优化器移动公共顶点、交换邻接关系、切分多边形或移除公共边。它只根据 RGB 重建误差评价拟合效果。

![同一只狐狸的三条拟合路径](docs/fox.gif)

从左到右，起点分别是随机生成的 30 个面、一个覆盖全图的矩形和 240 个面。三条路径都使用同一张图、同一个随机种子，最终都得到 30 个面。动画采样自实际计算过程。

## 看一次切割怎样改变画面

打开[演示站](https://rusching.github.io/poly-fit/#gallery)，拖动首页的分界线，看 30 个面如何表现《朱红侧影》脸颊上的阴影。切换到 **Compare**，让三种方法同步播放。展开 **Inspect each split and merge**，可以逐次查看哪条边出现或消失，以及局部优化有没有改变这次选择。

- **Featured** 有 7 张 AI 生成图和 Rusching 拍摄的 5 张旅行照。可以比较 30、80 和 240 面的效果。
- **Study images** 保留研究用的 12 张图。选择 **Overlay** 并打开 **Reference lines**，可以核对拟合边界和人工标注。另有 6 个已知结构的合成图形可供测试。
- [下载离线演示](https://github.com/Rusching/poly-fit/releases/download/v0.1.0/poly-fit-v0.1.0.html) 后，用支持 Canvas 和 gzip DecompressionStream 的现代浏览器打开，就能看完整回放。处理自己的照片和手动拖动顶点需要运行本地实验室。

## 本地运行

下载 [v0.1.0 源码](https://github.com/Rusching/poly-fit/releases/tag/v0.1.0) 并解压，或克隆仓库。安装 Python 3.10 及以上版本和支持 C++17 的 g++，把编译器加入 PATH。在可写的项目根目录中执行

```sh
python -m pip install -r requirements.txt
python server.py --preview
```

Windows 用户随后也可以双击 `preview.cmd`。原生库首次使用时编译到 `.build`。浏览器打开本机网站，点 **Open lab** 进入中文实验室。服务仅监听 127.0.0.1，按 Ctrl+C 退出。

实验室可以选择图片、设置面数、单步、暂停、回放和导出 PNG、SVG 或独立 HTML。在固定拓扑编辑器里还可以移动或锁定顶点。自选图像传给本机进程，导出的网格含图像信息，完整 PLAB 记录还包含原图数据。

### Python 和命令行

从仓库根目录导入项目自带的 `polyfit.py`。

```python
import polyfit

result = polyfit.fit(
    image="site/gallery/chelsea.png",
    polygons=30, method="reduction", initial_polygons=240,
    steps=200, seed=42,
)
result.save("chelsea.svg")
result.save("chelsea.png")
result.export_replay("chelsea.html")
print(len(result.faces), result.loss)
```

```sh
python polyfit.py site/gallery/fox.png --method growth --polygons 30 -o fox.svg
python polyfit.py site/gallery/fox.png --method random --seed 3 -o random.html
python polyfit.py site/gallery/fox.png --method reduction --initial-polygons 80 --merge M1 -o fox.png
```

输入可以是本地图像路径或 H×W×3 的 uint8 数组。图像按比例缩放到最长边 512 像素。目标面数为 2 至 500，默认 30。渐进合并的初始面数应高于目标，最多 1000。默认优化 200 步，前 10% 热身，进度到 60% 时达到目标面数，余下时间继续调整顶点。大网格或长回放需要更多时间和内存。

## 实验结果

| 30 面的生成方式 | RGB 均方误差 ↓ | 人工标注边界覆盖率 ↑ | 平均秒数 |
|---|---:|---:|---:|
| 随机初始化 30 面 | 0.012395 | 37.49% | 1.58 |
| 从 1 面生长 | 0.010347 | 43.00% | 2.42 |
| 从 240 面贪心合并 | 0.008738 | **49.70%** | 9.02 |
| 从 240 面局部试探合并 | **0.008697** | 49.56% | 23.08 |

每张研究图使用 5 个种子，先对同一张图取平均，再对 12 张图等权平均。人工标注的 62 条折线只用于事后评估。精选图没有计入表格。

在相同的 200 个全局步骤下，局部试探合并的平均颜色误差最低，贪心合并的平均覆盖率略高。计算时间相差很大。若在同一图和种子下最快方法结束时就停止，240 面起步的局部试探合并在 60 次运行中都还没有减到 30 面。

[完整实验与复现步骤](docs/06-experiments.md) · [合成图形恢复](docs/recovery.md) · [跨题材 CSV](site/data/results.csv) · [合成实验 CSV](site/data/recovery.csv)

## 算法原理

随机起点用 Voronoi 图创建网格，随后直接优化公共顶点。每个面取覆盖区域的面积加权平均 RGB。公共边移动时，一侧增加的区域恰好是另一侧减少的区域。沿边积分两侧颜色误差之差，可以计算端点应当怎样移动。算法允许凹多边形，每次接受的网格都必须保持合法的平面剖分。

[目标函数](docs/01-formulation.md) · [边界梯度及有限差分验证](docs/02-gradients.md) · [T1 邻接交换](docs/03-topology.md) · [分裂](docs/04-growth.md) · [合并与局部试探](docs/05-reduction.md)

### 来由与局限

本科时，我想把人像照片变成 WPAP 风格的多边形肖像。我会构造 Voronoi 图，也会求每个区域的平均颜色，后来卡在一个问题上。怎样告诉 Adam 一个公共顶点该往哪儿移动？几年后重新尝试，从公共边两侧的重建误差入手，终于能用梯度调整顶点了。接下来的问题也从一张脸扩展到了整张图，有限的多边形应该花在哪里？

很细的阴影对全图误差贡献很小，即使它对识别轮廓很重要，也可能在合并时消失。一次早期切割还可能限制后续的优化。现有实验描述了指定图像、初始化与预算下的结果，视觉质量还有待更大范围的检验。[局限和下一步问题](docs/07-limitations.md) · [相关工作](README.md#where-this-came-from)

## 构建与验证

静态网站构建只依赖 Python 标准库，目标目录须为空或尚未创建。发布工作流只读取经过审阅的 `site/` 和 `examples/featured/` 素材。以下命令分别生成静态目录、单文件演示并启动本地静态服务。

```sh
python -m bench.pages .build/pages
python -m bench.portable --featured .build/poly-fit.html
python -m http.server 8000 --bind 127.0.0.1 --directory .build/pages
```

打开 [本机演示](http://127.0.0.1:8000/)。省略 `--featured` 可导出仅含研究图的版本。显式使用 `--local` 导出的文件可能包含私有图片，请留在本机。

在项目根目录运行测试。浏览器测试另需 Node.js、Playwright 和 Chrome。

```sh
python -m unittest discover -s tests
node tests/test_site.cjs .build/poly-fit.html .build/pages
node tests/test_studio.cjs
```

## 许可与署名

软件 © 2026 Rusching，使用 [MIT 许可证](LICENSE)。图片及其视觉衍生内容的授权单独说明。5 张旅行照片由 Rusching 拍摄并保留全部权利，仓库仅包含低分辨率副本。另 7 张精选图由 AI 生成。研究图的作者、原始链接、许可与处理方式见[图片来源](corpus/SOURCES.md)。
