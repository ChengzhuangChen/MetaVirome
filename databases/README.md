# MetaVirome database setup

**English** · [繁體中文](README.zh-TW.md) · [简体中文](#简体中文)

[Full installation guide](../docs/INSTALL.md) · [完整中文安装说明](../docs/INSTALL.zh-CN.md)

This directory contains installers and validators. Store the data outside the source tree and pass the database parent directory to MetaVirome.

[Storage and time](../docs/INSTALL.md#storage-and-time) · [Database targets](../docs/INSTALL.md#database-layout-and-setup) · [Local inputs](../docs/INSTALL.md#local-inputs-and-partial-installs) · [Recovery](../docs/INSTALL.md#recovery)

## 简体中文

本目录保存数据库安装、校验和参考数据构建脚本，不保存大型数据库本体。

- [自定义数据库和环境安装路径](../docs/INSTALL.zh-CN.md#step-1获取源码并设置路径)
- [一行安装数据库](../docs/INSTALL.zh-CN.md#step-4一行安装数据库)
- [安装范围与参数](../docs/INSTALL.zh-CN.md#安装范围与参数)
- [空间和时间估算](../docs/INSTALL.zh-CN.md#空间和时间估算)
- [数据库目录与自动准备流程](../docs/INSTALL.zh-CN.md#数据库自动准备流程)
- [预览、检查与安装报告](../docs/INSTALL.zh-CN.md#预览检查与安装报告)
- [故障恢复](../docs/INSTALL.zh-CN.md#故障恢复)
- [分批准备与本地输入](../docs/INSTALL.zh-CN.md#分批准备与本地输入)
- [维护者：参考数据的构建、迁移与发布](../docs/INSTALL.zh-CN.md#维护者参考数据的构建迁移与发布)

用户只需提供数据库根目录，程序自动解析各数据库的固定子目录。不要将本地数据库副本提交到源码仓库。
