from sqlalchemy import Column, Integer, BigInteger, String, Float, Text, DateTime, Date, ForeignKey, ForeignKeyConstraint, Index, func
from sqlalchemy.orm import relationship
from app.db.base import Base
# 创建基类


class City(Base):
    """
    城市表
    用于统一管理携程城市信息，便于扩展多城市分析
    """
    __tablename__ = "cities"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True, comment="内部主键ID")
    city_id = Column(String(50), nullable=False, unique=True, index=True, comment="携程城市标识，如 chengdu104")
    city_name = Column(String(100), nullable=False, index=True, comment="城市名称，如 成都")
    province = Column(String(100), nullable=True, index=True, comment="所属省份")
    city_url = Column(String(255), nullable=True, comment="城市页面URL")

    created_at = Column(DateTime, server_default=func.now(), comment="创建时间")


    def __repr__(self):
        return f"<City(city_id={self.city_id}, name={self.city_name})>"


class CtripSight(Base):
    """
    携程景点完整信息表（requests 爬虫入库主表）
    说明：以 (city_id, ctrip_id) 做唯一约束，支持多城市同 ID 维度聚合分析
    """

    __tablename__ = "ctrip_sights"
    __table_args__ = (
        Index("ux_ctrip_sights_cityid_ctripid", "city_id", "ctrip_id", unique=True),
        Index("ix_ctrip_sights_city_id", "city_id"),
        Index("ix_ctrip_sights_score", "score"),
        Index("ix_ctrip_sights_heat_score", "heat_score"),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True, comment="内部主键ID")

    # 城市信息（冗余存储，便于离线分析与跨表 JOIN）
    city_id = Column(String(50), nullable=False, index=True, comment="携程城市标识，如 chengdu104")
    city_name = Column(String(100), nullable=False, index=True, comment="城市名称，如 成都")
    province = Column(String(100), nullable=True, index=True, comment="所属省份")

    # 景点链接与标识
    url = Column(String(512), nullable=True, comment="景点详情页URL")
    ctrip_id = Column(BigInteger, nullable=False, index=True, comment="携程景点ID")

    # 基础信息
    name = Column(String(255), nullable=False, index=True, comment="景点名称")
    address = Column(String(512), nullable=True, comment="景点地址")

    # 评分与榜单
    score = Column(Float, default=0.0, index=True, comment="综合评分")
    ranking_text = Column(String(255), nullable=True, comment="榜单排名描述")

    # 价格与运营
    price = Column(String(50), nullable=True, index=True, comment="门票价格文本，如'¥55'、'免费'、'暂无'")
    location = Column(String(100), nullable=True, comment="地理定位/区域")

    # 介绍与图片
    description = Column(Text, nullable=True, comment="景点简介")
    cover_image_urls = Column(Text, nullable=True, comment="封面图片URL列表（多个URL，可用分隔符或JSON存储）")

    # 评论聚合
    comment_count_all = Column(BigInteger, default=0, index=True, comment="全部评论数量")
    comment_count_good = Column(BigInteger, default=0, index=True, comment="好评数量")
    comment_count_after_buy = Column(BigInteger, default=0, index=True, comment="消费后评价数量")
    comment_count_bad = Column(BigInteger, default=0, index=True, comment="差评数量")

    # 热度
    heat_score = Column(Float, default=0.0, index=True, comment="热度分（详情页 heatScoreText，如 7.0）")

    # 元数据
    created_at = Column(DateTime, server_default=func.now(), comment="入库时间")
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间")

    # 与评论表关系（通过 (city_id, ctrip_id) 复合外键绑定）
    # comments = relationship("Comment", back_populates="ctrip_sight", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<CtripSight(city_id={self.city_id}, ctrip_id={self.ctrip_id}, name={self.name})>"


class Sight(Base):
    """
    景点信息表
    存储景点的基础信息、评分、价格等聚合数据
    """
    __tablename__ = "sights"
    __table_args__ = (
        Index("ix_sights_city_score", "city", "score"),
        Index("ix_sights_city_id", "city_id"),
        # 更严谨：同一城市下 ctrip_id 唯一（便于子表用 (city_id, ctrip_id) 复合外键关联）
        Index("ux_sights_cityid_ctripid", "city_id", "ctrip_id", unique=True),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True, comment="内部主键ID")
    # 携程景点ID（来自URL，如 /63456.html），作为业务主键
    ctrip_id = Column(BigInteger, nullable=False, unique=True, index=True, comment="携程景点ID")

    # 基础信息
    name = Column(String(255), nullable=False, index=True, comment="景点名称")
    address = Column(String(512), nullable=True, comment="景点地址")
    city = Column(String(100), nullable=True, index=True, comment="所在城市")
    city_id = Column(String(50), nullable=False, index=True, comment="城市标识，如 chengdu104")

    city_fk = Column(
        String(50),
        ForeignKey("cities.city_id", ondelete="CASCADE"),
        nullable=False,
        comment="关联城市表的 city_id"
    )

    # 热度与评价（热点分析核心）
    heat_score = Column(Float, default=0.0, index=True, comment="热度分（详情页 heatScoreText，如 7.0）")
    score = Column(Float, default=0.0, index=True, comment="综合评分")
    comment_count_all = Column(BigInteger, default=0, index=True, comment="全部评论数量")
    comment_count_good = Column(BigInteger, default=0, index=True, comment="好评数量")
    comment_count_after_buy = Column(BigInteger, default=0, index=True, comment="消费后评价数量")
    comment_count_bad = Column(BigInteger, default=0, index=True, comment="差评数量")
    ranking_text = Column(String(255), nullable=True, comment="榜单排名描述")

    # 价格与运营
    price = Column(String(50), nullable=True, index=True, comment="门票价格文本，如'¥55'、'免费'、'暂无'")
    location = Column(String(100), nullable=True)

    open_time = Column(String(1000), nullable=True, comment="开放时间描述")

    # 附加信息
    description = Column(Text, nullable=True, comment="景点简介")
    cover_image_urls = Column(Text, nullable=True, comment="封面图片URL列表（多个URL，可用分隔符或JSON存储）")
    user_avatar_url = Column(String(512), nullable=True, comment="评论用户头像URL（冗余字段，用于前端展示）")

    # 抓取/入库元数据（用于一次性快照或多次抓取对比）
    snapshot_at = Column(DateTime, server_default=func.now(), index=True, comment="数据快照时间（本次采集时间）")
    created_at = Column(DateTime, server_default=func.now(), comment="入库时间")
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间")

    # 建立与评论表的关系
    nearby_sights = relationship("NearbySight", back_populates="sight", cascade="all, delete-orphan")
    nearby_foods = relationship("NearbyFood", back_populates="sight", cascade="all, delete-orphan")
    nearby_shops = relationship("NearbyShop", back_populates="sight", cascade="all, delete-orphan")


    def __repr__(self):
        return f"<Sight(id={self.id}, ctrip_id={self.ctrip_id}, name={self.name})>"


# 新增景点详情页任务表（用于断点续爬/去重）
class SightListPage(Base):
    """
    景点详情页任务表（用于断点续爬/去重）

    说明：每个景点详情页 URL 单独存储一条记录（不是列表页）。
    """
    __tablename__ = "sight_list_pages"
    __table_args__ = (
        # 同一城市下同一景点只存一条任务
        Index("ux_sight_list_pages_cityid_ctripid", "city_id", "ctrip_id", unique=True),
        Index("ix_sight_list_pages_status", "status"),
        Index("ix_sight_list_pages_comment_status", "comment_status"),
        Index("ix_sight_list_pages_nearby_status", "nearby_status"),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True, comment="内部主键ID")
    city_id = Column(String(50), nullable=False, index=True, comment="城市标识，如 chengdu104")
    ctrip_id = Column(BigInteger, nullable=False, index=True, comment="携程景点ID（ctrip_id）")
    url = Column(String(512), nullable=False, comment="景点详情页URL")
    ticket_price = Column(String(50), nullable=True, comment="列表页门票价格文本，如 '¥120'/'免费'/'暂无'")
    location = Column(String(100), nullable=True)
    status = Column(String(20), nullable=False, default="pending", comment="任务状态：pending/running/completed/failed/blocked")
    comment_status = Column(String(20), nullable=False, default="pending", comment="评论任务状态：pending/running/completed/failed/blocked")
    nearby_status = Column(String(20), nullable=False, default="pending", comment="周边任务状态：pending/running/completed/failed/blocked")

    created_at = Column(DateTime, server_default=func.now(), comment="创建时间（北京时间口径）")
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), comment="更新时间（任一状态变更即更新，北京时间口径）")

    def __repr__(self):
        return f"<SightListPage(city_id={self.city_id}, ctrip_id={self.ctrip_id}, status={self.status})>"


class Comment(Base):
    """
    评论详情表
    用于存储具体的评论内容，做情感分析和词云
    """
    __tablename__ = "comments"
    __table_args__ = (
        Index("ix_comments_sight_date", "city_id", "sight_id", "comment_date"),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)

    # 复合关联字段：与 Sight 的 (city_id, ctrip_id) 对齐（独立爬虫更稳）
    city_id = Column(String(50), nullable=False, index=True, comment="城市标识，如 chengdu104")
    sight_id = Column(BigInteger, nullable=False, index=True, comment="携程景点ID（ctrip_id）")

    # 评论元数据
    user_avatar_url = Column(String(255), nullable=True, comment="用户头像")
    user_name = Column(String(255), nullable=True, comment="评论者昵称")
    content = Column(Text, nullable=False, comment="评论内容")
    img_urls = Column(Text, nullable=True, comment="评论图片URL列表，多个URL用逗号分隔")
    user_score = Column(Float, nullable=True, comment="用户打分")

    # 时间分析
    comment_date = Column(Date, nullable=True, index=True, comment="评论日期（YYYY-MM-DD，北京时间口径）")
    address_ip = Column(String(50), nullable=True, comment="IP属地，如'黑龙江'/'未知'")

    # 爬取时间
    crawled_at = Column(DateTime, server_default=func.now())

    # 建立反向关系
    # ctrip_sight = relationship("CtripSight", back_populates="comments")

    def __repr__(self):
        return f"<Comment(sight_id={self.sight_id}, date={self.comment_date})>"


class NearbySight(Base):
    """附近景点表（来自景点详情页的“附近景点”模块）"""
    __tablename__ = "nearby_sights"

    __table_args__ = (
        ForeignKeyConstraint(
            ["city_id", "sight_id"],
            ["sights.city_id", "sights.ctrip_id"],
            name="fk_nearby_sights_cityid_sightid_sights",
            ondelete="CASCADE",
        ),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    city_id = Column(String(50), nullable=False, index=True, comment="城市标识，如 chengdu104")
    sight_id = Column(BigInteger, nullable=False, index=True, comment="携程景点ID（ctrip_id）")

    name = Column(String(255), nullable=False, comment="附近景点名称")
    score = Column(Float, nullable=True, comment="评分")
    comment_count = Column(BigInteger, default=0, comment="点评数量")
    distance_text = Column(String(50), nullable=True, comment="直线距离文本，如'1.2km'")
    thumb_url = Column(String(512), nullable=True, comment="缩略图链接")

    sight = relationship("Sight", back_populates="nearby_sights")


class NearbyFood(Base):
    """附近美食表（来自景点详情页的“附近美食”模块）"""
    __tablename__ = "nearby_foods"

    __table_args__ = (
        ForeignKeyConstraint(
            ["city_id", "sight_id"],
            ["sights.city_id", "sights.ctrip_id"],
            name="fk_nearby_foods_cityid_sightid_sights",
            ondelete="CASCADE",
        ),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    city_id = Column(String(50), nullable=False, index=True, comment="城市标识，如 chengdu104")
    sight_id = Column(BigInteger, nullable=False, index=True, comment="携程景点ID（ctrip_id）")

    name = Column(String(255), nullable=False, comment="附近美食名称")
    score = Column(Float, nullable=True, comment="评分")
    comment_count = Column(BigInteger, default=0, comment="点评数量")
    distance_text = Column(String(50), nullable=True, comment="直线距离文本，如'800m'")
    thumb_url = Column(String(512), nullable=True, comment="缩略图链接")

    sight = relationship("Sight", back_populates="nearby_foods")


class NearbyShop(Base):
    """附近购物表（来自景点详情页的“附近购物”模块）"""
    __tablename__ = "nearby_shops"

    __table_args__ = (
        ForeignKeyConstraint(
            ["city_id", "sight_id"],
            ["sights.city_id", "sights.ctrip_id"],
            name="fk_nearby_shops_cityid_sightid_sights",
            ondelete="CASCADE",
        ),
    )

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    city_id = Column(String(50), nullable=False, index=True, comment="城市标识，如 chengdu104")
    sight_id = Column(BigInteger, nullable=False, index=True, comment="携程景点ID（ctrip_id）")

    name = Column(String(255), nullable=False, comment="附近购物名称")
    score = Column(Float, nullable=True, comment="评分")
    comment_count = Column(BigInteger, default=0, comment="点评数量")
    distance_text = Column(String(50), nullable=True, comment="直线距离文本，如'2km'")
    thumb_url = Column(String(512), nullable=True, comment="缩略图链接")

    sight = relationship("Sight", back_populates="nearby_shops")