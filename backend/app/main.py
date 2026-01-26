from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from app.api import analysis, comment, spider
app = FastAPI(title="Donate Chain API", version="0.1.0")

# 允许前端调用
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)




# 注册路由
app.include_router(analysis.router)
app.include_router(comment.router)
app.include_router(spider.router)
# app.include_router(donation.router)
# app.include_router(projects.router)

@app.get("/health")
def health():
    return {"status": "ok"}
