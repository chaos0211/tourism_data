# 前端启动
cd fronted

npm run dev


# 后端运行
cd backend
uvicorn app.main:app --reload --port 8000




# spark 配置路径
/opt/homebrew/Cellar/apache-spark/4.0.0/libexec/conf/spark-defaults.conf


爬虫执行
cd backend
python etl/sight_spider.py --from-db --to-mysql



1. 数据分析总体流程与代码映射

本系统的数据分析遵循标准流程：

数据获取 → 特征提取 → 特征预处理（数据清洗） → 特征降维 → 特征选择 → 特征组合 → 数据分析与可视化输出

对应到现有代码模块（后端）：
	•	数据获取：已完成（爬虫落库）
	•	表：cities / sights / comments（见 app/db/models/sight.py）
	•	分析 API（当前实现载体）：app/api/analysis.py
	•	城市榜单：GET /api/analytics/cities/heat-summary
	•	省级地图：GET /api/analytics/map/province-heat
	•	评论趋势：GET /api/analytics/cities/{city_id}/comment-trend
	•	其他分析：景点排行、景点深度等

说明：当前阶段“特征工程 + 清洗 + 建模”主要体现在 API 的 SQL 聚合与指数计算逻辑中。后续若要进一步工程化，可将特征层拆分为 services/features.py 等模块，但不影响当前交付。

⸻

2. 数据清洗说明（目的、过程、结果、缺失/异常处理、目标格式）

2.1 清洗目的

由于数据来源为网页爬虫，原始数据存在缺失、噪声、格式不统一等问题。数据清洗的目的包括：
	1.	保证统计口径一致：城市/省份命名统一，避免地图匹配失败或分组混乱。
	2.	保证计算稳定：缺失值与空值不应导致聚合结果为 NULL 或抛错。
	3.	避免异常值污染指标：例如评分越界、评论数为负等情况会破坏指数计算。
	4.	保证输出格式可视化友好：前端 ECharts 需要稳定的数值范围、可匹配的地域名称。

⸻

2.2 清洗过程（映射到当前代码）

清洗过程分为“查询时清洗（Query-time Cleaning）”和“显示时规范化（Presentation Normalization）”两层。当前代码主要采用查询时清洗，确保接口输出即可直接用于可视化。

A. 缺失值处理（Missing Values）

处理方式：COALESCE / 默认值兜底

在 read_city_heat_summary 中：
	•	comment_sum：func.coalesce(func.sum(Sight.comment_count_all), 0)
	•	heat_sum：func.coalesce(func.sum(Sight.heat_score), 0.0)
	•	heat_avg：func.coalesce(func.avg(Sight.heat_score), 0.0)
	•	score_avg：func.coalesce(func.avg(Sight.score), 0.0)

含义：
当某些景点字段缺失或聚合结果为空时，统一以 0 或 0.0 作为默认值，避免 NULL 传播导致后续计算异常。

在 read_city_comment_trend 中：
	•	对 comment_date 为空的记录显式过滤：
Comment.comment_date.is_not(None)
	•	若 bucket 为空则跳过：if b is None: continue

清洗结果：
接口输出字段 comment_sum/heat_sum/heat_avg/score_avg 均保证为数值型，不会出现 null，前端可直接渲染与排序。

⸻

B. 异常值处理（Outliers）

当前项目的异常值处理主要采用“规则约束 + 分析侧容错”策略（而不是强制落库修正），原因是：爬虫数据规模较小且用于可视化展示，优先保证系统稳定和输出可解释。

已实现的异常值防护：
	1.	归一化函数 min-max 对常量场景处理
if mx == mn: return [0.0 ...]
含义：当样本全部相同，避免除以 0，保证指数可计算。
	2.	趋势分析时间窗过滤
comment_date >= start_dt 且 <= end_dt
含义：过滤极端日期（如解析错误导致 1900/2100）对时间趋势造成污染。

建议补充但当前未显式写入的异常处理（你若要更严谨，可后续添加到清洗脚本中，而不必塞进 API）：
	•	Sight.score 合法范围：[0, 5]（越界置空或裁剪）
	•	评论数非负：comment_count_all >= 0
	•	热度非负：heat_score >= 0

清洗结果：
现有接口能稳定运行、稳定输出；异常值不会导致报错，但在指标解释上建议后续引入“规则裁剪”以提升严谨性。

⸻

C. 行政区命名规范化（Name Standardization）

这是你项目地图点亮的关键清洗环节：地图 GeoJSON 按 name 精确匹配，必须输出能匹配 china.json 的省级 name。

在 read_province_heat_map 中，通过 _geo_name() 完成规范化：
	•	直辖市：province == "直辖市" 且 city_name in {"北京","上海","天津","重庆"}
→ 输出 北京市/上海市/天津市/重庆市
	•	自治区/特区：广西/内蒙古/...
→ 输出 广西壮族自治区/内蒙古自治区/...
	•	普通省：湖北
→ 输出 湖北省

清洗结果：
接口输出的 name 可直接与 src/assets/maps/china.json 的 properties.name 匹配，从而地图能正确着色。

⸻

2.3 清洗目标格式（Data Contract）

为保证前后端对齐，本项目对关键分析接口约定输出格式（目标格式）如下：

城市热度榜单 /cities/heat-summary

每条记录必须包含：
	•	city_id（字符串）
	•	city_name（字符串）
	•	province（原始省份字段，可为空）
	•	sight_count（整数，≥0）
	•	comment_sum（整数，≥0）
	•	heat_sum（浮点，≥0）
	•	heat_avg（浮点，≥0）
	•	score_avg（浮点，0–5 理想）
	•	hot_index（浮点，范围 0–1）

省级热度地图 /map/province-heat

每条记录必须包含：
	•	name：必须与 GeoJSON 省级 name 匹配（如“湖北省”“北京市”）
	•	value：浮点，用于地图着色与排序（当前为 0.2–0.5 或 0–1 的指数值；前端可乘 100 显示）

评论趋势 /cities/{city_id}/comment-trend

返回结构：
	•	items: [{date: string, comment_count: int}]

⸻

3. 数据分析建模说明（选型、字段、目标）

你问的关键点是：“这是回归/聚类/关联规则吗？”
答案是：当前版本主要是“指标建模（Composite Index Modeling）+ 描述性统计分析（Descriptive Analytics）”，不是监督回归/聚类/关联规则。

这是合理的，因为你现阶段的核心交付是：
	•	城市热度分析（空间分布 + 榜单）
	•	景点画像（热度/评分/评论量关系）
	•	游客来源与时间趋势
	•	情感分布

这些属于典型 BI/数据分析系统的“描述性 + 指标体系”范畴。

⸻

3.1 当前已实现的建模：综合热度指数模型（城市级）

在 read_city_heat_summary 中实现：

输入特征（Features）

对每个城市聚合得到：
	•	heat_sum：Σ Sight.heat_score
	•	comment_sum：Σ Sight.comment_count_all
	•	sight_count：count(Sight.id)

预处理（Normalization）

对上述三个特征分别做 min-max 归一化（在样本城市内）：
	•	heat_n
	•	comment_n
	•	sight_n

指数构造（Index Composition）

综合热度指数：

hot_index = 0.5*heat_n + 0.3*comment_n + 0.2*sight_n

这属于：
	•	特征降维：从 3 维压缩为 1 维指数
	•	特征组合：线性加权组合形成业务可解释指标

⸻

3.2 省级地图“点亮模型”（省级可视化指数）

在 read_province_heat_map 中实现，其性质是“可视化投影”，用于解决样本稀疏的展示需求：
	•	有数据省份：对省内“有景点数据的城市”先算城市指数（默认用 hot_index 逻辑或 metric 指定），再做省内平均，最后映射到 0.20–0.50。
	•	无数据省份：稳定伪随机 0.20–0.50，保证地图完整点亮。

强调：这是可视化层面的策略，不应被描述为“全国省级真实热度”。

⸻

3.3 未来可扩展的建模（如果要更“算法化”）

为了让“建模”部分更丰富，但不破坏现有系统目标，可按优先级引入：
	1.	聚类（Clustering）：城市分群（“高热高评”“高热低评”“低热高评”等）
	•	字段：heat_sum/comment_sum/sight_count/score_avg/heat_avg
	•	输出：城市类别标签 + 雷达图/散点图展示
	2.	回归/预测（Regression/Forecasting）：评论趋势预测（旺季预测）
	•	字段：comment_date 按月聚合
	•	输出：未来 1–3 个月预测值（用于趋势图扩展）
	3.	关联规则（Association Rules）：更适合“用户-景点-标签”或“行程组合”数据
	•	你当前缺乏“同一用户多景点行为序列”，所以不建议在当前数据上硬做

⸻

4. 分析目标与结果的统一规划（对齐前端页面与接口）

为了避免“随意填数据”，必须把每一个页面模块对应到：
	•	目标（Goal）
	•	输入字段（Tables/Fields）
	•	特征（Features）
	•	输出结果（Result Contract）
	•	可视化（Chart）
	•	接口（API）

下面给你一个统一规划表（可直接写在项目说明里）。

⸻

4.1 城市热度分析页（你正在做的页面）

目标
	•	识别热门城市、热门省份
	•	展示城市热度空间分布
	•	观察城市评论趋势（时间维度）

输入字段
	•	cities.city_id, city_name, province
	•	sights.city_fk, heat_score, comment_count_all, score
	•	comments.city_id, comment_date

特征提取
	•	城市聚合：heat_sum, comment_sum, sight_count, heat_avg, score_avg
	•	趋势聚合：按月 comment_count

清洗
	•	缺失值：COALESCE → 0
	•	时间：过滤 comment_date is not null；限定时间窗
	•	省份命名：geo_name 映射

建模
	•	城市指数：min-max + 加权求和 → hot_index
	•	省级可视化指数：省内城市指数平均 + 映射（点亮策略）

输出结果
	•	榜单：TopN CityStatsOut
	•	地图：[{name,value}]
	•	趋势：[{date, comment_count}]

对应接口
	•	/cities/heat-summary
	•	/map/province-heat
	•	/cities/{city_id}/comment-trend

⸻

4.2 景点画像分析

目标
	•	识别“高热度高口碑”的必去景点
	•	分析热度与评分、评论量关系

输入字段
	•	sights.heat_score, score, comment_count_all
	•	sights.city_fk

建模/规则
	•	“必去景点”定义（可解释规则）：
	•	heat_score 位于前 10%
	•	score ≥ 4.5
	•	comment_count_all ≥ 某阈值（如中位数以上）

输出
	•	景点列表 + 气泡散点图数据

⸻

4.3 游客来源分析（comments.address_ip）

目标
	•	统计游客来源省份分布
	•	形成城市吸引半径（“外地游客比例”）

输入字段
	•	comments.address_ip, city_id

清洗
	•	address_ip 为空 → “未知”
	•	省份归一化（与地图同口径）

输出
	•	省份占比 TopN、外地比例、热力图

⸻

4.4 时间与情感分析

目标
	•	旺季识别：按月/周评论量波动
	•	情感分布：正/负/中占比

输入字段
	•	comments.comment_date, sentiment_label, user_score, content

清洗
	•	时间字段不可解析 → 剔除或置空不参与趋势
	•	情感标签缺失 → 用规则补（如 user_score ≥4 → Positive 等，你的深度接口已有类似做法）

输出
	•	趋势折线图、情感饼图/堆叠柱状图

⸻

5. 你当前项目“统一口径”的关键建议（避免导师质疑）
	1.	把 hot_index 明确为“样本内相对指数（0–1）”
	2.	地图 value 明确为“省级可视化投影值”，不宣称全国统计
	3.	前端展示统一单位：如果 visualMap 0–100，则统一展示为百分制（value*100），并在 tooltip 标注“指数（百分制）”。

⸻

如果你愿意，我下一步可以把这份说明变成更“工程化”的版本：
在 README.md 里增加一个 **“数据口径与指标定义（Data Contract & Metrics）”**章节，并给每个接口附上输入字段、公式、返回示例 JSON。这样项目交付时导师查看仓库就能一眼看懂，不会再觉得“随意填充数据”。

