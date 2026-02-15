# 戒了吗 - 打卡记录网站

一个基于 FastAPI 构建的打卡记录网站，帮助用户记录和跟踪各种习惯的养成过程。

## 功能特点

- **用户认证系统**：注册、登录、密码重置
- **打卡记录**：支持多种类型的打卡，记录每日进度
- **社区互动**：用户之间可以互相查看、点赞、评论
- **排名系统**：基于打卡数据的用户排名
- **个人资料**：用户个人信息管理和打卡历史查看
- **实时通知**：通过 WebSocket 实现的实时消息通知
- **管理后台**：管理员功能，包括用户管理、内容审核等

## 技术栈

- **后端**：Python 3.9+, FastAPI
- **数据库**：SQLite (默认)，支持 MySQL
- **前端**：HTML5, CSS3, JavaScript
- **认证**：Session-based 认证
- **实时通信**：WebSocket
- **部署**：支持 Docker, 传统服务器部署

## 快速开始

### 环境要求

- Python 3.9 或更高版本
- pip 包管理器

### 安装步骤

1. **克隆仓库**

```bash
git clone https://github.com/yourusername/jieleme.git
cd jieleme
```

2. **创建虚拟环境**

```bash
# Windows
python -m venv venv
venv\Scripts\activate

# Linux/Mac
python3 -m venv venv
source venv/bin/activate
```

3. **安装依赖**

```bash
pip install -r requirements.txt
```

4. **配置环境变量**

复制 `.env.example` 文件并重命名为 `.env`，然后根据需要修改配置。

5. **启动应用**

```bash
# 开发模式
python main.py

# 生产模式
uvicorn main:app --host 0.0.0.0 --port 8000 --workers 4
```

应用将在 `http://localhost:8000` 上运行。

## 项目结构

```
jieleme/
├── app/              # 应用核心代码
│   ├── config.py     # 配置管理
│   ├── database.py   # 数据库连接
│   ├── logger.py     # 日志配置
│   ├── middleware/   # 中间件
│   ├── models/       # 数据模型
│   ├── routers/      # API 路由
│   ├── schemas/      # 数据验证
│   ├── services/     # 业务逻辑
│   └── utils/        # 工具函数
├── static/           # 静态文件
├── templates/        # HTML 模板
├── main.py           # 应用入口
├── requirements.txt  # 依赖项
├── .env.example      # 环境变量示例
└── README.md         # 项目说明
```

## API 文档

启动应用后，可以通过以下地址访问自动生成的 API 文档：

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## 贡献

欢迎提交 Issue 和 Pull Request 来改进这个项目。

## 许可证

MIT License

## 联系方式

- 项目地址: https://github.com/yourusername/jieleme
- 问题反馈: https://github.com/yourusername/jieleme/issues
