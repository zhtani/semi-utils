# semi-utils

> [![hugo-papermod](https://img.shields.io/badge/Semi--Utils-@LeslieVan-red)](https://github.com/leslievan/semi-utils)
> [![download](https://img.shields.io/github/downloads/leslievan/semi-utils/total.svg)](https://github.com/leslievan/semit-utils/releases)
> [![release](https://img.shields.io/github/v/release/leslievan/semi-utils)](https://github.com/leslievan/semi-utils/releases)
> [![license](https://img.shields.io/github/license/leslievan/semi-utils)](https://github.com/leslievan/semi-utils/blob/master/LICENSE)
> ![language](https://img.shields.io/github/languages/top/leslievan/semi-utils?color=orange)
>
> **这是一个用于给照片批量添加水印、处理照片像素比、图像色彩和质量的工具。**

如果您觉得程序对您有所帮助的话，可以点击 [Sponsor](https:/su/cdn.lsvm.xyz/wechat.jpg) 按钮请作者喝杯咖啡，谢谢！


## 开发文档

**[Wiki](../../wiki)**

## 效果展示

| 模板                                     | 描述                                      | 效果                                      |
|----------------------------------------|-----------------------------------------|-----------------------------------------|
| [standard1](./static/standard1.json)   | 经典 EXIF 水印，包含相机型号、镜头、焦距、光圈、快门、ISO、拍摄时间和相机品牌 Logo | ![standard1](./static/standard1.jpeg)   |
| [standard2](./static/standard2.json)   | 在 standard1 基础上添加圆角、阴影效果和留白，适合社交媒体分享 | ![standard2](./static/standard2.jpeg)   |
| [nikon_blur](./static/nikon_blur.json) | 尼康风格水印，相机型号中的红色「Z」字高亮，配合模糊背景效果 | ![nikon_blur](./static/nikon_blur.jpeg) |
| [blur](./static/blur.json)             | 简洁风格，相机型号+参数垂直居中展示，配合模糊背景效果 | ![blur](./static/blur.jpeg)             |
| [normal1](./static/normal1.json)       | 极简风格，右下角显示拍摄参数，低调不抢眼 | ![normal1](./static/normal1.jpeg)       |
| [normal2](./static/normal2.json)       | 文件夹名称+拍摄时间，橙色文字，简洁实用 | ![normal2](./static/normal2.jpeg)       |
| [center_logo](./static/center_logo.json) | 中心 Logo 水印，可自定义四周文字内容 | ![center_logo](./static/center_logo.jpeg)       |


## 修改 Logo / 品牌图标

新版没有 `config.yaml`，Logo 不是写在配置里的，而是按**文件名自动匹配相机品牌**：

`core/jinja2renders.py` 里的 `auto_logo()` 会取照片 EXIF 的 `Make`（如 `SONY`），在 `config/logos/` 里找文件名是品牌名子串的图片（`sony.png` → `sony` in `sony` ✔）。找不到时用 `default.png`。

三种改法，按需要选：

| 需求 | 做法 |
| --- | --- |
| 换个 Logo 图片 | 用同名文件覆盖 `config/logos/sony.png`（或 canon/nikon/leica…），文件名保持不变 |
| 给新品牌加 Logo | 放进 `config/logos/`，文件名用品牌名的小写子串，如 `hasselblad.png`、`fujifilm.png` |
| 指定某品牌用某张图 | 编辑 `config/logos/logo_map.json`，例如 `{"sony": "sony_alpha.png"}`，优先于自动匹配 |
| 所有照片都用同一张固定 Logo | 改模板 JSON，把 `"right_logo": "{{auto_logo()}}"` 换成固定路径，如 `"right_logo": "config/logos/my_logo.png"` |

模板文件在 `config/templates/*.json`，也能在界面上改：右侧「配置管理」→ 选中模板 →「编辑配置」→「保存配置」，改完预览立刻能看到。

> 提示：自动匹配是「文件名 ⊂ 品牌名」，所以 `sony_white.png` 这种长文件名**不会**匹配到 `sony`，想用长文件名就写进 `logo_map.json`。

## 手动镜头 / 参数校正

手动镜头没有电子触点，机身不会写入镜头型号、焦距、光圈等信息，水印上就会出现 `----`、`f/-` 之类的空缺。为此加了「水印预览」面板：

- 在文件列表点击照片即打开面板（面板右上角可关闭"点击文件自动打开"）；
- 左边是水印效果大图，右边是拍摄参数；输入框里的灰色文字是照片自带的 EXIF 值，直接输入即覆盖，**改一个字符预览就跟着变**（约 0.5 秒，不闪屏）；
- 缺少 EXIF 的字段标黄「缺」，填好后标记自动消失；
- 顶部可**直接切换模板**看不同排版效果，不用退回主界面；
- 快捷键：`←` / `→` 上一张 / 下一张，`Esc` 关闭，`Enter` 立即刷新并保存，滚轮缩放、拖动平移、双击复位；
- 「改动即存」开启时，输入停 1 秒自动保存，关面板/换照片前也会落盘，不用每次点保存；
- 「保存并看下一张」适合整批手动镜头照片一张张过；「套用到已选 N 张」可把一组参数一次写给多张；
- 「镜头预设」把镜头/焦距/光圈/快门/ISO 存成一条，之后一键套用；
- 手动参数保存在 `config/exif_overrides.json`（按文件路径索引），生成时覆盖 EXIF 同名参数，**不会修改原图**。

预览默认按长边 1100px 渲染，约 0.5 秒（命中缓存 10ms 内）；需要和最终输出逐像素一致时勾选「精确预览（原尺寸，较慢）」。

## 输出质量与白边

- **输出质量**默认 `100`（`config/config.ini` 的 `quality`），配套 `subsampling = 0`（4:4:4，不抽色度），要压体积就把 quality 调到 85–95。
- **白边**是「配置管理」里的「添加白边」开关，宽度按**图片短边**的百分比算（默认 2.5%），预览面板底部也有个「白边」勾选框，切换即时看效果并写回配置。

白边的落法按模板类型自动选择，保证水印不被盖掉：

| 模板类型 | 效果 |
| --- | --- |
| 底栏式（处理器是 `watermark`，如「标准水印」） | 照片四周留白 + 底部留白加宽写参数，和 2024 版 `white_margin` 的成品一致 |
| 压图式（如「文件夹名+右下角参数」「背景模糊」） | 整幅成图外套一圈等宽白框，水印位置不变 |

实现见 `core/margin.py`：前者给 `watermark` 注入 `left/right/top_margin`，后者在管道末尾追加 `margin` 处理器。想在模板层面固定白边，直接在模板 JSON 里写 `left_margin`/`top_margin`/`bottom_margin`/`margin_color` 即可，配置里的开关只补模板没写的部分。

## 许可证

Semi-Utils 的发布基于 [Apache License 2.0](LICENSE).

### exiftool

Semi-Utils 引用了 [exiftool](https://exiftool.org/)，其发布基于 [GPL v1 + Artistic License 2.0](https://exiftool.org/#license)。


## 关于

[![Stargazers over time](https://starchart.cc/leslievan/semi-utils.svg)](https://starchart.cc/leslievan/semi-utils)
