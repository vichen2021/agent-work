---
name: fix-dotnet-build-errors
description: 修复 .NET Framework 项目的编译错误。当用户提到"修复编译错误"、"编译报错"、"build error"、"编译失败"时触发此技能。适用于处理字段重命名、类型引用缺失、DTO类字段变更等常见编译错误。
---

# Fix .NET Framework Build Errors

帮助用户修复 .NET Framework 项目的编译错误。

## MSBuild 路径

**.NET Framework 项目不能使用 `dotnet build`，必须使用 MSBuild。**

MSBuild 路径，常见位置 依次尝试，若找不到通知用户：
```
C:\Program Files\Microsoft Visual Studio\18\Community\MSBuild\Current\Bin\amd64\MSBuild.exe
C:\Program Files\Microsoft Visual Studio\2022\Community\MSBuild\Current\Bin\amd64\MSBuild.exe
C:\Program Files (x86)\Microsoft Visual Studio\2022\Community\MSBuild\Current\Bin\MSBuild.exe
C:\Program Files (x86)\Microsoft Visual Studio\2019\Enterprise\MSBuild\Current\Bin\MSBuild.exe
```

## 编译命令

```bash
"<MSBuild路径>" "<解决方案文件.sln>" -t:Build -p:Configuration=Debug -v:minimal
```

**重要**：
- 让用户提供 MSBuild 路径和解决方案文件路径
- 解决方案文件可能是 `.sln` 或某个 `.csproj`
- 提取错误：`... | grep -E "error CS"`

## 工作流程

### 1. 编译获取错误

首先编译项目获取具体的错误信息，提取错误行：
```bash
# 过滤错误行
... | grep -E "error CS"
```

### 2. 分类错误

常见错误类型及处理策略：

| 错误代码 | 含义 | 处理方式 |
|---------|------|---------|
| CS0117 | 类型未包含定义 | 字段已重命名或删除，需更新引用 |
| CS1061 | 类型未包含方法/属性 | 同上，或方法签名变更 |
| CS0246 | 找不到类型 | 缺少 using 引用或类型不存在 |
| CS0234 | 命名空间不存在 | 缺少引用或命名空间错误 |

### 3. 定位并修复

对每个错误：

1. **读取报错文件的相关行**
2. **搜索正确的字段/类型名称**
   ```bash
   # 搜索类定义
   grep -r "class ClassName" --include="*.cs"

   # 搜索字段定义
   grep -r "字段名" --include="*.cs" 路径
   ```
3. **分析并修复**
   - 字段重命名：更新引用代码
   - 缺少 using：添加正确的 using 语句
   - 类型不存在：检查是否拼写错误或需创建
4. **重新编译验证**

### 4. 批量修复技巧

当同一类错误出现多次时：

1. 使用 `Edit` 工具的 `replace_all` 参数批量替换
2. 先修复核心类型定义，再修复引用
3. 优先修复 Model/DTO 层，再修复 BLL/Controller 层

## 常见场景

### 场景1：字段重命名（如 RESID → UMID）

```
错误：XXX未包含"RESID"的定义
```

**处理**：
1. 搜索该字段的新名称（如 UMID）
2. 更新所有引用
3. 注意检查 DTO 类是否也需要添加新字段

### 场景2：缺少 using 引用

```
错误：未能找到类型或命名空间名"TypeName"
```

**处理**：
1. 搜索该类型所在的命名空间
2. 在文件顶部添加 `using Namespace;`

### 场景3：DTO 类字段不一致

```
错误：DTO类未包含某字段
```

**处理**：
1. 检查 DTO 类定义，确认字段名
2. 如果字段已变更，更新 DTO 类或调用代码
3. 可能需要在 DTO 类中添加缺失字段

### 场景4：DbContext 配置错误

```
错误：Property(e => e.FieldName) 类型未包含定义
```

**处理**：
1. 定位到 DbContext 的 OnModelCreating 方法
2. 更新字段配置以匹配实体类

### 场景5：构造函数参数不匹配

```
错误：构造函数没有接受 N 个参数的重载
```

**处理**：
1. 检查构造函数定义
2. 添加缺少的参数或修改构造函数签名

## 注意事项

1. **不要假设路径** - 让用户提供 MSBuild 和解决方案路径
2. **每次修复后重新编译** - 确保修复有效
3. **保留旧字段** - 如果是数据迁移场景，保留旧字段用于过渡期
4. **优先核心项目** - 先修复 Model/BLL 等核心层，再处理辅助项目
5. **忽略非关键错误** - 某些辅助项目（如测试项目）的错误可能不影响主功能

## 输出格式

每次修复后报告：
```
修复文件: 文件路径
修改内容: 简要说明
剩余错误数: N
```

最终报告：
```
编译成功项目列表：
- Project1 ✅
- Project2 ✅

跳过的项目（非关键）：
- TestProject (缺少引用)
```
