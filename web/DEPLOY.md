# 泸州大贰 · 手机离线网页 App（PWA）使用与发布指南

## 1. 先在本地试玩（电脑 + 手机同 Wi-Fi）
在项目根目录运行：
```bash
node serve_web.mjs
```
- 电脑浏览器打开 `http://localhost:8080`
- 手机连同一 Wi-Fi，打开终端里打印的 `http://192.168.x.x:8080` 即可横屏试玩。

*(注：本地局域网 HTTP 可以试玩，但安卓浏览器只允许 **HTTPS** 网址启用离线缓存和“安装为独立 App”。)*

---

## 2. 免费发布到线上（实现离线单机 + 改完自动更新）

### 推荐方式：Cloudflare Pages（国内访问较稳，永久免费）
1. 将本项目推送到你的 GitHub 仓库。
2. 登录 [Cloudflare Dashboard](https://dash.cloudflare.com/) → **Workers & Pages** → **Create** → **Pages** → **Connect to Git**。
3. 选择你的仓库，构建配置如下：
   - **Framework preset**：None
   - **Build command**：留空
   - **Build output directory**：`web`
4. 点击部署，几秒后会得到一个永久免费的 `https://xxx.pages.dev` 网址。

### 备选方式：GitHub Pages（最省事）
在仓库 **Settings → Pages** 中将发布源指向 `web/`（或通过 GitHub Actions 发布 `web/` 目录）。

---

## 3. 安装到安卓手机桌面（像独立 App 一样全屏离线玩）
1. 在安卓手机上用 **Edge** 或 **Chrome** 打开上面部署好的 HTTPS 网址。
2. 点击浏览器右上角菜单（`⋮` 或 `···`）→ **安装应用 / 添加到主屏幕**。
3. 返回手机桌面，点开“泸州大贰”图标：
   - 自动以**全屏横屏无地址栏**方式打开；
   - 第一次打开后即完整缓存全部代码与音效，**断网/坐地铁也能单机玩**。

---

## 4. 以后怎么改代码与更新？
1. 在电脑上修改 `web/` 里的逻辑、AI 或界面，跑一次测试验证：
   ```bash
   node --test web/tests/core.test.mjs
   ```
2. 把 `web/sw.js` 第一行的版本号改大一点（例如 `luzhou-daer-v1.0.1`）。
3. `git push` 推送到仓库，Cloudflare Pages / GitHub Pages 几十秒内自动部署。
4. 手机联网打开“泸州大贰”，顶部会自动弹出 **“✨ 发现新版本，点此立即更新”**，点一下即完成升级，**永久无需重新打包或下载 APK**。
