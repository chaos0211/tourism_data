# ---- build stage ----
FROM node:18-alpine AS build

WORKDIR /app

# npm 加速（可选，国内网络强烈建议）
RUN npm config set registry https://registry.npmmirror.com

COPY package*.json ./
RUN npm install

COPY . .
RUN npm run build

# ---- runtime stage ----
FROM nginx:alpine

# 用我们自己的 nginx.conf 替换默认配置
COPY nginx.conf /etc/nginx/nginx.conf

# 拷贝构建产物到 nginx html 目录
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80
CMD ["nginx", "-g", "daemon off;"]