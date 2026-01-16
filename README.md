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

# 各个组件说明
CategoryPie.vue 分布饼图
TrendChart.vue 趋势图
DonationTrendSimple.vue 捐赠趋势简易图
StatsCards.vue  小卡片组件
ProjectList.vue  列表组件

