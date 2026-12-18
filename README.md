# SpectraView · Spectrum Viewer

Windows CCD 光谱浏览、时间序列对比和批量导出。安装依赖后双击 run.bat 或运行 python main.py。使用 python check.py 可在 synthetic 目录生成合成示例并运行测试。

    python -m pip install -r requirements.txt
    python main.py

## 看第一张图

原始 CSV 如果有同目录下 XLSX 子文件夹中的同名 .xlsx，未手动指定波长文件时默认取该表第一列。点击 Auto axis 可清除手动选择并重新加载。请确保同名表采用相同通道标定。

启动时只列出 synthetic 文件名，点击 A.csv，再按 Ctrl 选择 B.xlsx。A 有一个零基准和一个缺失值，B 波长间隔不等。首次选择真实目录会替换演示目录，再次 Open Folder 追加目录。扫描只看当前层。Refresh 重新扫描，Remove folders 仅清空列表。Ctrl / Shift 多选，列表顺序用于图板编号。

- 选择实验文件夹，保持 Auto。宽表读取首个工作表，A1 为 Wavelength 或空白，首行其他列是秒，允许 bare_si、BareSi、dark 参考列，自动跳过。时间取原表。其他表头可手动指定 Wide。轴必须严格单调，降序将连同数据一起反转。
- 打开包含原始 CCD 数据的文件夹，先点 Wavelength file 选与通道匹配的 XLSX 或单列 CSV。也可用 synthetic/raw/axis.csv 配合该目录的 CCD.csv。独立文件首列为数值，可带 Wavelength 表头。原始每行一帧，首行为连续 0…N−1 时自动跳过，尾随逗号产生的全空末列忽略。可以强制 Channel IDs 为 Yes 或 No。默认首帧 0.5 秒，间隔 0.5 秒，按需修改后点 Reload selection。请确认所用波长标定匹配仪器。
- CSV 使用 UTF-8 逗号分隔。空值记作 NaN，缺失数据以白色和断线呈现。矩阵始终是 float64 [波长, 时间]，不补值。波长文件、采样配置对当前批次共用，轴不同的多实验推荐直接选各自带轴的宽表。
- 鼠标拖动平移，滚轮缩放。单击地图用该点替换两个列表。输入多个值用英文逗号分隔，按 Enter 或 Apply curves，十字线跟随第一项。滑块按第一个实验帧序号工作，替换时间列表。请求超范围时取最近端点，图例显示实际值，长图例可悬停。多选时以左侧信息核对完整路径。参考时间留空取各自首帧。归一化为独立数组，零分母与无效值留空。
- Shared color scale 按当前实验组共用范围。Set limits 输入当前标签的 Min、Max 并锁定；Auto 解除锁定。切换归一化方法或参考时间会重置归一化色限。独立调轴先取消对应 Link，再选 Panel，X / Y 输入 min,max；Reset View 恢复全图。
- Export Figure 导出当前地图视野或完整曲线，支持 PNG/PDF/SVG。尺寸格式为宽像素,高像素,DPI。多实验并排时应增大输出宽度。Export Data 在选定目录创建时间戳子目录。Current map 导出当前模式全矩阵，Full raw 导出原始全矩阵，Visible raw 按各地图视野截取原始采样点。曲线按当前归一化开关导出，每条单独一个 CSV。导出基于原始网格，非截图。
- 缓存采用不压缩 NPZ，避免重复解析 Excel 和压缩开销，三数组和 JSON 元数据打包在一个文件。按绝对路径、大小、纳秒修改时间、解析配置及标定文件签名失效。保留旧版本直到 Clear Cache。RAM cache MB 是 LRU 原始数据预算，Reload 后生效，不含当前绘图、归一化和解析临时内存。大批量比较请按需选择。后台工作队列串行处理，旧读取完成后不会覆盖新选择。
- 在项目目录运行 python check.py 进行合成数据测试。临时创建两份大 CSV，需要约 400 MB 可用磁盘。性能结果随硬件、文件系统和窗口尺寸变化。


## 多时间点光谱提取

在右侧 SELECTION 的 t s 栏输入时间（秒），按 Enter 或 Apply curves。例如：

- 550 或 100, 200, 300
- 100:500:20 表示起点、终点、正步长，步长正好落到终点时包含终点。
- 100, 200:300:10, 550 可以混合使用，支持中文逗号。
- 0.5:100:0.5 一次请求 200 帧。单次最多展开 100000 个请求。

每个实验独立匹配最近采样，等距时选较早帧。越界输入跳过并在状态栏提示，匹配到同一帧只保留一次。普通点击热图或移动滑块选择单帧。Ctrl + 点击按所点击实验的实际采样时间增删。Clear Selection 清空时间选择。两张热图的竖线与曲线颜色一致，Time colors 可更换色图。超过 12 条可见光谱时显示时间色条。Show / hide 可查看所有实际时间并隐藏曲线，不改变选中数据。Spectrum nm、Intensity 输入 min, max 后按 Apply spectrum axes，留空自动缩放。

多选后在 Export Data 中使用 Export Selected Spectra。每个实验单独保存于新目录，列为 Wavelength、100.0 s 等。默认导出完整波长及原始值，不受显示归一化和隐藏状态影响。Visible Spectrum wavelengths only 按 Spectrum 图横轴截取原通道。主动勾选 Normalized intensity 才输出已计算的归一化值。CSV 使用 17 位有效数字，XLSX 写入可往返的浮点数值。Excel 重新保存可能舍入。超过 16383 个时间列请用 CSV。

Reflectance Fit 中选 Series 和原始强度导出表，使用时间列自动识别。数值表头延续原有倍率，带 s 的表头始终按秒。文件不含暗场或参考，按实际情况设置 Dark correction、曝光和 Bare Si 参考。请勿将未扣暗数据当作已校正数据。没有暗场列时不能选择 Column。诊断时保留原始数据文件。

