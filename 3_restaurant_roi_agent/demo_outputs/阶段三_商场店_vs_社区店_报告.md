# 餐饮加盟选址与投资测算报告（阶段二受控工作流）

> 数据口径：示例/模拟数据与确定性计算；本报告用于辅助理解投资测算，不构成投资建议，不代替用户作出投资决策。
- 配置版本：2026.12-v1 [来源:assumption] [EV-8E9781D2]
- 方案版本号：1 版 [来源:computed] [EV-48F9DD2C]

## 一、项目画像与报告重点
- 城市：杭州 [来源:user] [EV-DAD3812C]
- 品类：茶饮 [来源:user] [EV-1A9AE963]
- 店型：商场店 [来源:user] [EV-89492115]
- 店型面积：30 ㎡ [来源:user] [EV-B3A1129F]
- 总预算：300,000 元 [来源:user] [EV-AE458B63]
- 商圈：湖滨商圈 [来源:user] [EV-841304D6]
- 品牌：蜜雪冰城（示例） [来源:user] [EV-6976C92A]
- 经营经验：首次开店（新手） [来源:user] [EV-5C0A352E]
- 在店程度：全职在店 [来源:user] [EV-02B6520B]
- 风险偏好：保守型 [来源:user] [EV-BABC40C6]
- 画像适配的报告重点：总投入与资金缺口、回本周期、现金流安全垫、新手开店避坑清单、坪效与产能、盈亏平衡单量、悲观情景、最坏情况下现金流、保守阈值

## 二、数据来源与口径声明
- 候选点位：HZ-MALL-01 [来源:mock] [EV-AD4D1CE8]
- 点位名称：杭州湖滨商圈·某购物中心（示例点位） [来源:mock] [EV-8E707991]
- 位置数据来源：mock [来源:mock] [EV-E1194918]
- 口径声明：客流/人口/车流/热力指数为相对指数，不是精确人数，也不是百分比。
- 口径声明：TGI = 区域占比 ÷ 城市占比，1 为城市基准，TGI 不是百分比。
- 口径声明：POI 数量统计点位记录，可能包含商场分区，不等同于独立门店数。
- 口径声明：可达圈按中心点与出行条件查询，不按月份统计，面积为平方公里。
- 口径声明：网格热力指数仅作相对比较，不是人数或占比。
- 口径声明：营收为区间估算（基准日均单量 × 面积修正 × 位置修正系数 × 情景系数），不是精确预测；不得把“客流指数 × 转化率 = 营收”当作确定性公式。

## 三、位置诊断
- 月均天级客流指数：150,000 （相对指数） [来源:mock] [EV-6078A01A]
- 城市基准客流指数：105,000 （相对指数） [来源:assumption] [EV-1C8C4A0B]
- 客流倍数（点位指数 ÷ 城市基准）：1.4286 倍 [来源:computed] [EV-E13B46AB]
- 消费等级（相对分级）：8.0 级 [来源:mock] [EV-9E6DC52A]
- 核心客群 TGI（相对倍数）：1.32 [来源:mock] [EV-A93B96F3]
- 客群年龄/画像匹配片段：18-30岁年轻客群 [来源:mock] [EV-58253366]
- 步行十分钟可达面积：0.8500 km² [来源:mock] [EV-BE76507D]
- 直接竞品数量（同品类 POI）：14 条 [来源:mock] [EV-85A73502]
- 同品牌点位数量：1 条 [来源:mock] [EV-04B68731]
- 需求型配套点位数量：30 条 [来源:mock] [EV-B5E7B86F]
- 网格热力指数峰值：100.0 [来源:mock] [EV-9622C1DE]
- 车流指数（相对指数）：1,446,230 [来源:mock] [EV-97FB3EFB]
- 位置数据置信度：0.72 [来源:mock] [EV-82C0E47F]

## 四、位置侧营收区间（示例/模拟口径）
- 基准日均单量（品类 × 店型）：225.00 单/日 [来源:assumption] [EV-7FCBBA40]
- 店型面积修正系数：1.0000 倍 [来源:computed] [EV-12185005]
- 位置因子·客流规模：1.4286 倍 [来源:computed] [EV-71FE73AB]
- 位置因子·客群年龄/TGI 匹配：1.3500 倍 [来源:computed] [EV-86B5F5E5]
- 位置因子·消费水平：1.2500 倍 [来源:computed] [EV-9C519E1F]
- 位置因子·可达圈：1.0625 倍 [来源:computed] [EV-F0F91B99]
- 位置因子·竞争与配套：0.7980 倍 [来源:computed] [EV-28EE005A]
- 位置因子·车流/热力：1.1050 倍 [来源:computed] [EV-6F1DFFA3]
- 其中：直接竞品竞争因子：0.7125 倍 [来源:computed] [EV-D57CCA93]
- 其中：需求型配套因子：1.1200 倍 [来源:computed] [EV-B09910D6]
- 位置修正系数（六类因子加权合计）：1.1784 倍 [来源:computed] [EV-FAFA314A]

| 情景 | 情景系数 | 日均单量 | 日营业额 | 月营业额 |
|---|---|---|---|---|
| 乐观 | 1.18 倍 [来源:assumption] [EV-81B4149E] | 312.87 单/日 [来源:computed] [EV-BA5F1C21] | 5,631.66 元/日 [来源:computed] [EV-5C5AEFA5] | 168,949.80 元/月 [来源:computed] [EV-B5BCD979] |
| 中性 | 1.00 倍 [来源:assumption] [EV-6E7F210D] | 265.14 单/日 [来源:computed] [EV-505C83AB] | 4,772.52 元/日 [来源:computed] [EV-B85B3A6C] | 143,175.60 元/月 [来源:computed] [EV-A975A3E5] |
| 悲观 | 0.80 倍 [来源:assumption] [EV-BE2F144C] | 212.11 单/日 [来源:computed] [EV-BE5A9F06] | 3,817.98 元/日 [来源:computed] [EV-1D38034D] | 114,539.40 元/月 [来源:computed] [EV-062EA2C1] |

- 悲观情景权重（按风险偏好）：0.40 权重 [来源:assumption] [EV-0E667834]
- 风险偏好加权日均单量（仅用于风险展示）：251.09 单/日 [来源:computed] [EV-E164F67A]
- 风险偏好加权月营业额（仅用于风险展示）：135,587.25 元/月 [来源:computed] [EV-4ABE41C4]

## 五、一次性投入与预算
- 加盟费：38,000.00 元 [来源:assumption] [EV-F535A177]
- 品牌保证金：10,000.00 元 [来源:assumption] [EV-74D2025C]
- 装修：54,000.00 元 [来源:assumption] [EV-0F093E53]
- 设备：60,000.00 元 [来源:assumption] [EV-DA25C4A8]
- 首批原料：15,000.00 元 [来源:assumption] [EV-83E38C6B]
- 证照/培训：5,000.00 元 [来源:assumption] [EV-76F286D2]
- 开业营销：10,000.00 元 [来源:assumption] [EV-A3190492]
- 转让费：0.00 元 [来源:assumption] [EV-627D1931]
- 房租押金：15,600.00 元 [来源:mock] [EV-30031EF6]
- 流动资金：113,450.00 元 [来源:assumption] [EV-F2D97EB2]
- 一次性投入合计：321,050.00 元 [来源:computed] [EV-C59B8897]
- 其中可退保证金/押金（存在扣减风险）：25,600.00 元 [来源:computed] [EV-2F4BC82B]
- 预算缺口：21,050.00 元 [来源:computed] [EV-577EC6C4]
- 预算剩余（负数表示缺口）：-21,050.00 元 [来源:computed] [EV-C8335EDF]
- 预算使用率：107.02 % [来源:computed] [EV-A241E188]
- 流动资金预留月数：5.0 个月 [来源:assumption] [EV-F7971E90]

## 六、月度成本、月净现金流与盈亏平衡
- 租金：7,800.00 元/月 [来源:mock] [EV-C80FF404]
- 人工：9,200.00 元/月 [来源:assumption] [EV-DAC97044]
- 水电：840.00 元/月 [来源:assumption] [EV-DEBCED6E]
- 杂费及物业：1,550.00 元/月 [来源:assumption] [EV-D2D186D5]
- 折旧摊销：1,900.00 元/月 [来源:assumption] [EV-35252081]
- 管理费：300.00 元/月 [来源:assumption] [EV-409C698F]
- 营销：3,000.00 元/月 [来源:assumption] [EV-DD265357]
- 月度固定成本合计（含折旧摊销）：24,590.00 元/月 [来源:computed] [EV-817E0AB1]
- 月度固定现金成本（不含折旧摊销）：22,690.00 元/月 [来源:computed] [EV-80C30036]
- 客单价：18.00 元/单 [来源:assumption] [EV-5BD8CA76]
- 月营业天数：30 天/月 [来源:assumption] [EV-1831D5FB]
- 变动成本率合计（食材 + 平台）：42.00 % [来源:computed] [EV-9DB070F9]
- 食材成本率：36.00 % [来源:assumption] [EV-E2F643F2]
- 平台佣金率：6.00 % [来源:assumption] [EV-4F02BF02]
- 计算用日均单量（中性）：265.14 单/日 [来源:computed] [EV-AB8DD95A]
- 日营业额（中性）：4,772.52 元/日 [来源:computed] [EV-EC329CB0]
- 月营业额（中性）：143,175.60 元/月 [来源:computed] [EV-53D4014B]
- 月食材成本：51,543.22 元/月 [来源:computed] [EV-89788143]
- 月平台佣金：8,590.54 元/月 [来源:computed] [EV-964D6C73]
- 月变动成本合计：60,133.76 元/月 [来源:computed] [EV-AB318D52]
- 月度总成本（含折旧摊销）：84,723.76 元/月 [来源:computed] [EV-225CB3DD]
- 月净现金流：60,351.84 元/月 [来源:computed] [EV-D0FD8431]
- 月会计利润（含折旧摊销）：58,451.84 元/月 [来源:computed] [EV-7970FA0A]
- 静态回本周期：5.32 个月 [来源:computed] [EV-CA096B44]
- 盈亏平衡日均单量：78.51 单/日 [来源:computed] [EV-925BC9DD]
- 盈亏平衡日营业额：1,413.22 元/日 [来源:computed] [EV-775FCDD9]

## 七、三情景财务结果
| 情景 | 情景日均单量 | 情景月营业额 | 情景月净现金流 | 情景月会计利润 | 情景回本周期 |
|---|---|---|---|---|---|
| 乐观 | 312.87 单/日 [来源:computed] [EV-EC986C84] | 168,949.80 元/月 [来源:computed] [EV-46EA2DA3] | 75,300.88 元/月 [来源:computed] [EV-3F41D7FC] | 73,400.88 元/月 [来源:computed] [EV-10E6879B] | 4.26 个月 [来源:computed] [EV-4811BBE2] |
| 中性 | 265.14 单/日 [来源:computed] [EV-08E543F5] | 143,175.60 元/月 [来源:computed] [EV-50AAE2AF] | 60,351.84 元/月 [来源:computed] [EV-5EC3FD57] | 58,451.84 元/月 [来源:computed] [EV-6E5DCE74] | 5.32 个月 [来源:computed] [EV-57F4507A] |
| 悲观 | 212.11 单/日 [来源:computed] [EV-ADDB85AC] | 114,539.40 元/月 [来源:computed] [EV-51FB1BB1] | 43,742.86 元/月 [来源:computed] [EV-D1E32C9D] | 41,842.86 元/月 [来源:computed] [EV-37041D64] | 7.34 个月 [来源:computed] [EV-F3473E79] |

## 八、选址评分与结论
| 评分组件 | 原始指标 | 组件得分 | 权重 | 加权得分 |
|---|---|---|---|---|
| 客流规模 | 1.43 [来源:computed] [EV-6F41DDD9] | 100.00 分 [来源:computed] [EV-BC355BED] | 0.22 [来源:assumption] [EV-64B3D94E] | 22.00 分 [来源:computed] [EV-43463FE6] |
| 竞争与配套 | 0.80 [来源:computed] [EV-304FA0E7] | 42.57 分 [来源:computed] [EV-35E5555B] | 0.18 [来源:assumption] [EV-DA8C376D] | 7.66 分 [来源:computed] [EV-A9D5B3AB] |
| 消费水平 | 1.25 [来源:computed] [EV-4AA1C2BF] | 100.00 分 [来源:computed] [EV-8672A333] | 0.14 [来源:assumption] [EV-2582AC56] | 14.00 分 [来源:computed] [EV-510F2FB4] |
| 可达圈 | 1.06 [来源:computed] [EV-E4F7D289] | 70.31 分 [来源:computed] [EV-86F88A47] | 0.10 [来源:assumption] [EV-E4683ADF] | 7.03 分 [来源:computed] [EV-4507F0C8] |
| 客群匹配 | 1.35 [来源:computed] [EV-E2016372] | 100.00 分 [来源:computed] [EV-249AEB77] | 0.16 [来源:assumption] [EV-7849EE9F] | 16.00 分 [来源:computed] [EV-9AA3E057] |
| 财务回报（回本与预算） | 5.32 回本周期 5.32 个月 [来源:computed] [EV-8103B41C] | 75.00 分 [来源:computed] [EV-229F372F] | 0.20 [来源:assumption] [EV-DCA7BECD] | 15.00 分 [来源:computed] [EV-CDC9EB1F] |
- 综合评分（可加性加权）：81.69 分 [来源:computed] [EV-4F9006B5]
- 推荐阈值（按画像调整后）：78.00 分 [来源:assumption] [EV-143BA2A3]
- 谨慎阈值（按画像调整后）：63.00 分 [来源:assumption] [EV-ECE63C0C]
- 回本周期阈值（风险偏好）：24.00 个月 [来源:assumption] [EV-78E8A1E5]
- 选址结论：需谨慎评估 [来源:computed] [EV-DD667384]
- 判定依据：一次性投入超出预算，存在资金缺口，不能评为推荐。
- 判定依据：预算缺口触发财务评分扣分，并限制最高结论为谨慎评估。

## 九、敏感性分析与反事实解释
- 日均单量 -10% [来源:assumption] [EV-97060227]：月净现金流变为 52,048.92 元/月 [来源:computed] [EV-73738240]（变动 -8,302.92 元/月 [EV-C2570F23]）；回本周期变为 6.17 个月 [来源:computed] [EV-B487ACF9]，较基准变动 0.85 个月 [来源:computed] [EV-185ED4F0]；综合评分变为 81.69 分 [EV-0BE12A92]。
- 日均单量 -20% [来源:assumption] [EV-4FABD418]：月净现金流变为 43,742.86 元/月 [来源:computed] [EV-93CFE738]（变动 -16,608.98 元/月 [EV-F23CE358]）；回本周期变为 7.34 个月 [来源:computed] [EV-A46092A3]，较基准变动 2.02 个月 [来源:computed] [EV-65D755BB]；综合评分变为 81.69 分 [EV-C30D4161]。
- 客单价 -5% [来源:assumption] [EV-DAEF9112]：月净现金流变为 56,199.69 元/月 [来源:computed] [EV-1D8D9F21]（变动 -4,152.15 元/月 [EV-39975AFE]）；回本周期变为 5.71 个月 [来源:computed] [EV-463422B2]，较基准变动 0.39 个月 [来源:computed] [EV-55C42CD2]；综合评分变为 81.69 分 [EV-55A10B06]。
- 客单价 -10% [来源:assumption] [EV-2A59B6E7]：月净现金流变为 52,047.69 元/月 [来源:computed] [EV-8E7A40C7]（变动 -8,304.15 元/月 [EV-C0273C61]）；回本周期变为 6.17 个月 [来源:computed] [EV-F8A36B59]，较基准变动 0.85 个月 [来源:computed] [EV-E2CAEE4D]；综合评分变为 81.69 分 [EV-293D2C5C]。
- 租金 +10% [来源:assumption] [EV-35524890]：月净现金流变为 59,571.84 元/月 [来源:computed] [EV-22F0533F]（变动 -780.00 元/月 [EV-2B44789D]）；回本周期变为 5.39 个月 [来源:computed] [EV-AC627347]，较基准变动 0.07 个月 [来源:computed] [EV-1D61261A]；综合评分变为 81.69 分 [EV-05625068]。
- 食材成本率 +3pct [来源:assumption] [EV-485EDE54]：月净现金流变为 56,056.58 元/月 [来源:computed] [EV-6BA44D76]（变动 -4,295.26 元/月 [EV-2E1BB514]）；回本周期变为 5.73 个月 [来源:computed] [EV-1E1C5C73]，较基准变动 0.41 个月 [来源:computed] [EV-E8804825]；综合评分变为 81.69 分 [EV-FC1A2149]。
- 人工 +10% [来源:assumption] [EV-0A417479]：月净现金流变为 59,431.84 元/月 [来源:computed] [EV-87186BD8]（变动 -920.00 元/月 [EV-3D9591C9]）；回本周期变为 5.40 个月 [来源:computed] [EV-11568B5E]，较基准变动 0.08 个月 [来源:computed] [EV-455D2557]；综合评分变为 81.69 分 [EV-D3DB57E0]。
**反事实解释**：若直接竞品数量减少 1 家（竞争密度下降） [来源:assumption] [EV-EF7570FF]，直接竞品数量由 14 条 [EV-16FF0826] 变为 13 条 [EV-17D3571C]，位置修正系数由 1.1784 [EV-80C95E2A] 变为 1.1843 [EV-E2CD785E]，中性日均单量由 265.14 单/日 [EV-D841F9AE] 变为 266.46 单/日 [EV-0FEEC80A]，月净现金流变为 60,765.28 元/月 [EV-737E3954]，综合评分由 81.69 分 [EV-4F9006B5] 变为 82.38 分 [EV-376686AB]，回本周期变为 5.28 个月 [来源:computed] [EV-ECB5033D]（较基准变动 -0.04 个月 [来源:computed] [EV-E8F6CDF8]）。

## 十、动态风险提示
- 一次性投入 321,050 元 [来源:computed] [EV-C59B8897] 超过总预算 300,000 元 [来源:user] [EV-AE458B63]，资金缺口 21,050 元 [来源:computed] [EV-577EC6C4]，需补充资金或调整店型/面积。
- 直接竞品数量为 14 条 [来源:mock] [EV-85A73502]，竞争密度偏高（POI 数量可能包含商场分区，不等同独立门店数）。
- 当前画像为保守型风险偏好，请优先核对悲观情景与最坏现金流；推荐阈值已按画像收紧 [来源:assumption] [EV-78E8A1E5]。
- 提示：以上风险由本次测算结果动态生成；本报告不构成投资建议，签约前请以品牌方最新招商资料、真实租金合同、实地客流核验与专业意见为准。

## 十一、计算公式与假设清单（可审计）
- 以下公式来自本次 CalculationResult 的 formula 字段，输入与引用见证据编号与 calculation_results.input_refs：
```text
upfront_total = franchise_fee + deposit + decoration + equipment + first_stock + license_training + opening_marketing + transfer_fee + rent_deposit + working_capital
monthly_fixed_total = monthly_rent + monthly_labor + monthly_utilities + monthly_misc + monthly_depreciation + monthly_management_fee + monthly_marketing
monthly_fixed_cash_total = monthly_fixed_total - monthly_depreciation
daily_revenue = avg_ticket × daily_orders
monthly_revenue = daily_revenue × operating_days
cogs_cost = monthly_revenue × cogs_ratio
platform_commission = monthly_revenue × platform_fee_ratio
monthly_net_cashflow = monthly_revenue - (monthly_fixed_total - monthly_depreciation) - cogs_cost - platform_commission
monthly_accounting_profit = monthly_revenue - monthly_fixed_total - cogs_cost - platform_commission
payback_months = upfront_total ÷ monthly_net_cashflow（仅当 monthly_net_cashflow > 0；否则为 null 表示当前假设下无法回本）
breakeven_daily_revenue = monthly_fixed_total ÷ (1 - cogs_ratio - platform_fee_ratio) ÷ operating_days
breakeven_daily_orders = breakeven_daily_revenue ÷ avg_ticket
budget_gap = max(0, upfront_total - budget)
revenue.base_daily_orders = 配置基准日均单量（品类 × 店型，来自 engine_config.revenue_model）
revenue.area_factor = (area_sqm ÷ reference_sqm) ^ area_elasticity，截断到配置上下界
revenue.location_factor = Σ weight_i × factor_i（traffic/audience/consumption/reachability/competition/vitality）
revenue.neutral_daily_orders = base_daily_orders × area_factor × location_factor × scenario_multiplier(中性)
revenue.pessimistic_daily_orders = base_daily_orders × area_factor × location_factor × scenario_multiplier(悲观)
revenue.optimistic_daily_orders = base_daily_orders × area_factor × location_factor × scenario_multiplier(乐观)
score.total = Σ score_weight_i × component_score_i（6 个可加性组件）
sensitivity.counterfactual.total_score = 直接竞品数量减少 1 家后重算：位置修正系数 → 日均单量 → 月净现金流 → 回本周期 → 综合评分
```
- 全部权重、阈值、默认成本与情景系数均来自版本化配置 engine_config.json，配置版本见报告开头证据。


## 附录 A：候选点位对比（后端结果，非预测）

| 候选 | 店型 | 点位 | 位置修正系数 | 中性月营收 | 一次性投入 | 月净现金流 | 回本周期 | 盈亏平衡日均单量 | 综合评分 | 结论 |
|---|---|---|---|---|---|---|---|---|---|---|
| 阶段三演示·杭州茶饮·商场店 | 商场店 | HZ-MALL-01 | 1.1784 | 143175.6 | 321050.0 | 60351.84 | 5.32 个月 | 78.51 | 81.69 | 需谨慎评估 |
| 阶段三演示·杭州茶饮·社区店 | 社区店 | HZ-COMM-01 | 0.9349 | 96341.4 | 311300.0 | 40658.02 | 7.66 个月 | 56.26 | 63.03 | 需谨慎评估 |

- 对比口径：差值为 候选B - 候选A；仅由后端结果相减，不构成预测；月净现金流差 -19693.82 元，中性月营收差 -46834.2 元，回本周期差 2.34 个月，综合评分差 -18.66 分。
- 阶段三演示·杭州茶饮·商场店 风险：一次性投入 321,050 元 [来源:computed] [EV-C59B8897] 超过总预算 300,000 元 [来源:user] [EV-AE458B63]，资金缺口 21,050 元 [来源:computed] [EV-577EC6C4]，需补充资金或调整店型/面积。
- 阶段三演示·杭州茶饮·商场店 风险：直接竞品数量为 14 条 [来源:mock] [EV-85A73502]，竞争密度偏高（POI 数量可能包含商场分区，不等同独立门店数）。
- 阶段三演示·杭州茶饮·商场店 风险：当前画像为保守型风险偏好，请优先核对悲观情景与最坏现金流；推荐阈值已按画像收紧 [来源:assumption] [EV-78E8A1E5]。
- 阶段三演示·杭州茶饮·社区店 风险：一次性投入 311,300 元 [来源:computed] [EV-ED371AFB] 超过总预算 300,000 元 [来源:user] [EV-8CA3B9D4]，资金缺口 11,300 元 [来源:computed] [EV-911A2B4E]，需补充资金或调整店型/面积。
- 阶段三演示·杭州茶饮·社区店 风险：位置修正系数为 0.9349 [来源:computed] [EV-28ECEB2F]，低于中性基准，位置条件对营收形成拖累。
- 阶段三演示·杭州茶饮·社区店 风险：当前画像为保守型风险偏好，请优先核对悲观情景与最坏现金流；推荐阈值已按画像收紧 [来源:assumption] [EV-68A8F882]。

## 附录 B：证据附录（evidence_id 可追溯）

> 来源徽标：`[来源:user]` 用户输入；`[来源:mock]` 示例/模拟数据；`[来源:mcp]` 云睿 MCP 查询；`[来源:assumption]` 模型假设/配置；`[来源:computed]` 确定性计算。

| 证据编号 | 指标 | 来源 | 数值 | 单位 | 工具/来源名 | 参数 | 口径 | 时间 | 置信度 | 血缘 |
|---|---|---|---|---|---|---|---|---|---|---|
| EV-02B6520B | 在店程度（profile.involvement） | [来源:user] user | 全职在店 | — | — | {"config_version": "2026.12-v1"} | 用户输入/确认的画像字段 | 2026-12-26T12:29:48+00:00 | 0.95 | — |
| EV-03D0C269 | 食材成本率 +3pct综合评分变动（sensitivity.cogs_plus_3pct.delta_total_score） | [来源:computed] computed | 0 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后综合评分 - 基准综合评分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-4F9006B5, EV-FC1A2149 |
| EV-04B68731 | 同品牌点位数量（loc.same_brand_count） | [来源:mock] mock | 1 | 条 | location.get_snapshot | {"config_version": "2026.12-v1", "site_id": "HZ-MALL-01"} | 同品牌 POI 点位记录数，可能包含商场分区 | 2026-12-26T12:29:48+00:00 | 0.72 | — |
| EV-05625068 | 租金 +10%后综合评分（sensitivity.rent_plus_10.new_total_score） | [来源:computed] computed | 81.69 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 单因子扰动后重算的加权评分 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-062EA2C1 | 悲观情景月营业额（revenue.scenario.pessimistic.monthly_revenue） | [来源:computed] computed | 114,539.40 | 元/月 | — | {"config_version": "2026.12-v1"} | 日营业额 × 月营业天数 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-1D38034D, EV-1831D5FB |
| EV-08E543F5 | 中性情景计算日均单量（calc.scenario.neutral.daily_orders） | [来源:computed] computed | 265.14 | 单/日 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 情景日均单量 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-505C83AB |
| EV-0A417479 | 敏感性扰动·人工 +10%（sensitivity.labor_plus_10.label） | [来源:assumption] assumption | 人工 +10% | — | engine_config.sensitivity.perturbations | {"config_version": "2026.12-v1", "key": "labor_plus_10"} | 配置的单因子扰动 | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-0BE12A92 | 日均单量 -10%后综合评分（sensitivity.daily_orders_minus_10.new_total_score） | [来源:computed] computed | 81.69 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 单因子扰动后重算的加权评分 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-0E667834 | 悲观情景权重（conservative）（revenue.scenario_weights.pessimistic） | [来源:assumption] assumption | 0.4 | 权重 | engine_config.profile_adjustments.risk_preference.scenario_weights | {"config_version": "2026.12-v1", "risk_preference": "conservative"} | 按风险偏好配置的三档情景权重；保守型提高悲观情景权重，权重合计为 1 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-0F093E53 | 一次性投入·装修（assumption.decoration） | [来源:assumption] assumption | 54,000.00 | 元 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "decoration", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；不是品牌真实报价 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-0FEEC80A | 反事实后中性日均单量（sensitivity.counterfactual.new_neutral_daily_orders） | [来源:computed] computed | 266.46 | 单/日 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 直接竞品减少后重算的中性日均单量 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-E2CD785E, EV-D841F9AE |
| EV-10E6879B | 乐观情景月会计利润（calc.scenario.optimistic.monthly_accounting_profit） | [来源:computed] computed | 73,400.88 | 元/月 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 月营业额 - 月度总成本（含折旧摊销） | 2026-12-26T12:29:48+00:00 | 0.9 | EV-46EA2DA3, EV-817E0AB1, EV-E2F643F2, EV-4F02BF02 |
| EV-11568B5E | 人工 +10%后回本周期（sensitivity.labor_plus_10.new_payback_months） | [来源:computed] computed | 5.4 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1", "new_value": 10120.0, "parameter": "monthly_labor"} | 单因子扰动后重算的回本周期 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-12185005 | 店型面积修正系数（revenue.area_factor） | [来源:computed] computed | 1 | 倍 | — | {"config_version": "2026.12-v1"} | (面积÷参考面积)^弹性，截断到配置上下界 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-B3A1129F, EV-7FCBBA40 |
| EV-143BA2A3 | 推荐阈值（按画像调整后）（score.threshold_recommended） | [来源:assumption] assumption | 78 | 分 | engine_config.scoring.verdict_thresholds | {"config_version": "2026.12-v1", "experience": "first_timer", "risk_preference": "conservative"} | 风险偏好基础阈值 + 经验阈值调整 | 2026-12-26T12:29:48+00:00 | 0.75 | — |
| EV-16FF0826 | 反事实前直接竞品数量（sensitivity.counterfactual.old_direct_competitors） | [来源:computed] computed | 14 | 条 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 反事实前直接竞品点位记录数 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-85A73502 |
| EV-17D3571C | 反事实后直接竞品数量（sensitivity.counterfactual.new_direct_competitors） | [来源:computed] computed | 13 | 条 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 反事实后直接竞品点位记录数（减少 1 家，下限为零） | 2026-12-26T12:29:48+00:00 | 0.9 | EV-16FF0826 |
| EV-1831D5FB | 月营业天数假设（assumption.operating_days） | [来源:assumption] assumption | 30 | 天/月 | finance_v2.build_engine_assumptions | {"config_version": "2026.12-v1"} | 示例经营假设 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-185ED4F0 | 日均单量 -10%回本周期变动（sensitivity.daily_orders_minus_10.delta_payback_months） | [来源:computed] computed | 0.85 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后回本周期 - 基准回本周期（正数表示回本变慢） | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-1A9AE963 | 品类（profile.category） | [来源:user] user | 茶饮 | — | — | {"config_version": "2026.12-v1"} | 用户输入/确认的品类 | 2026-12-26T12:29:48+00:00 | 0.95 | — |
| EV-1C8C4A0B | 城市基准客流指数（loc.city_baseline_index） | [来源:assumption] assumption | 105,000.00 | 指数 | engine_config:city_baseline | {"city": "杭州", "config_version": "2026.12-v1"} | 城市基准客流指数为示例假设值，用于把点位指数换算为相对倍数；不是人数 | 2026-12-26T12:29:48+00:00 | 0.6 | — |
| EV-1D38034D | 悲观情景日营业额（revenue.scenario.pessimistic.daily_revenue） | [来源:computed] computed | 3,817.98 | 元/日 | — | {"config_version": "2026.12-v1"} | 日均单量 × 客单价 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-BE5A9F06, EV-5BD8CA76 |
| EV-1D61261A | 租金 +10%回本周期变动（sensitivity.rent_plus_10.delta_payback_months） | [来源:computed] computed | 0.07 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后回本周期 - 基准回本周期（正数表示回本变慢） | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-1D8D9F21 | 客单价 -5%后月净现金流（sensitivity.avg_ticket_minus_5.new_monthly_net_cashflow） | [来源:computed] computed | 56,199.69 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1", "new_value": 17.1, "parameter": "avg_ticket"} | 单因子扰动后重算的月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-1E1C5C73 | 食材成本率 +3pct后回本周期（sensitivity.cogs_plus_3pct.new_payback_months） | [来源:computed] computed | 5.73 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1", "new_value": 0.39, "parameter": "cogs_ratio"} | 单因子扰动后重算的回本周期 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-225CB3DD | 月度总成本（含折旧摊销）（calc.monthly_total_cost） | [来源:computed] computed | 84,723.76 | 元/月 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 月度总成本 = 月度固定成本 + 月变动成本 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-817E0AB1, EV-AB318D52 |
| EV-229F372F | 财务回报（回本与预算）得分（score.component.financial.score） | [来源:computed] computed | 75 | 分 | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 按配置零分点/满分点线性归一化到 0–100，财务组件含预算缺口扣分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-CA096B44, EV-577EC6C4 |
| EV-22F0533F | 租金 +10%后月净现金流（sensitivity.rent_plus_10.new_monthly_net_cashflow） | [来源:computed] computed | 59,571.84 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1", "new_value": 8580.0, "parameter": "monthly_rent"} | 单因子扰动后重算的月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-249AEB77 | 客群匹配得分（score.component.audience.score） | [来源:computed] computed | 100 | 分 | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 按配置零分点/满分点线性归一化到 0–100，财务组件含预算缺口扣分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-86B5F5E5 |
| EV-2582AC56 | 消费水平权重（score.component.consumption.weight） | [来源:assumption] assumption | 0.14 | 权重 | engine_config.scoring.weights | {"component": "consumption", "config_version": "2026.12-v1"} | 可加性评分权重（配置化） | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-258ADD4B | 反事实综合评分变动（sensitivity.counterfactual.delta_total_score） | [来源:computed] computed | 0.69 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 反事实后综合评分 - 基准综合评分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-4F9006B5, EV-376686AB |
| EV-27BA0403 | 日均单量 -20%综合评分变动（sensitivity.daily_orders_minus_20.delta_total_score） | [来源:computed] computed | 0 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后综合评分 - 基准综合评分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-4F9006B5, EV-C30D4161 |
| EV-28EE005A | 位置因子·竞争与配套（revenue.factor.competition） | [来源:computed] computed | 0.798 | 倍 | — | {"config_version": "2026.12-v1", "weight": 0.22} | 位置修正因子的加权项：权重 0.22；竞争修正系数 = 直接竞品因子 × 同品牌因子 × 需求型配套因子 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-D57CCA93, EV-B09910D6 |
| EV-293D2C5C | 客单价 -10%后综合评分（sensitivity.avg_ticket_minus_10.new_total_score） | [来源:computed] computed | 81.69 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 单因子扰动后重算的加权评分 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-2A59B6E7 | 敏感性扰动·客单价 -10%（sensitivity.avg_ticket_minus_10.label） | [来源:assumption] assumption | 客单价 -10% | — | engine_config.sensitivity.perturbations | {"config_version": "2026.12-v1", "key": "avg_ticket_minus_10"} | 配置的单因子扰动 | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-2B44789D | 租金 +10%月净现金流变动（sensitivity.rent_plus_10.delta_monthly_net_cashflow） | [来源:computed] computed | -780 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后月净现金流 - 基准月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-D0FD8431, EV-22F0533F |
| EV-2E1BB514 | 食材成本率 +3pct月净现金流变动（sensitivity.cogs_plus_3pct.delta_monthly_net_cashflow） | [来源:computed] computed | -4,295.26 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后月净现金流 - 基准月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-D0FD8431, EV-6BA44D76 |
| EV-2F4BC82B | 其中可退保证金/押金（calc.one_time_recoverable） | [来源:computed] computed | 25,600.00 | 元 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 品牌保证金 + 房租押金，理论上可退但存在扣减风险 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-74D2025C, EV-30031EF6 |
| EV-30031EF6 | 一次性投入·房租押金（assumption.rent_deposit） | [来源:mock] mock | 15,600.00 | 元 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "rent_deposit", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；不是品牌真实报价 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-304FA0E7 | 竞争与配套原始指标（score.component.competition.raw） | [来源:computed] computed | 0.798 | — | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 评分组件原始指标 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-35252081 | 月度成本·折旧摊销（assumption.monthly_depreciation） | [来源:assumption] assumption | 1,900.00 | 元/月 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "monthly_depreciation", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；折旧摊销按（装修+设备）÷折旧年限÷12 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-35524890 | 敏感性扰动·租金 +10%（sensitivity.rent_plus_10.label） | [来源:assumption] assumption | 租金 +10% | — | engine_config.sensitivity.perturbations | {"config_version": "2026.12-v1", "key": "rent_plus_10"} | 配置的单因子扰动 | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-35E5555B | 竞争与配套得分（score.component.competition.score） | [来源:computed] computed | 42.57 | 分 | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 按配置零分点/满分点线性归一化到 0–100，财务组件含预算缺口扣分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-28EE005A |
| EV-37041D64 | 悲观情景月会计利润（calc.scenario.pessimistic.monthly_accounting_profit） | [来源:computed] computed | 41,842.86 | 元/月 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 月营业额 - 月度总成本（含折旧摊销） | 2026-12-26T12:29:48+00:00 | 0.9 | EV-51FB1BB1, EV-817E0AB1, EV-E2F643F2, EV-4F02BF02 |
| EV-376686AB | 反事实后综合评分（sensitivity.counterfactual.new_total_score） | [来源:computed] computed | 82.38 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 反事实重算后的综合评分 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-381783DC | 结论代码（score.verdict_code） | [来源:computed] computed | cautious | — | scoring_v2.score_site | {"config_version": "2026.12-v1"} | recommended / cautious / not_recommended | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-39975AFE | 客单价 -5%月净现金流变动（sensitivity.avg_ticket_minus_5.delta_monthly_net_cashflow） | [来源:computed] computed | -4,152.15 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后月净现金流 - 基准月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-D0FD8431, EV-1D8D9F21 |
| EV-3A05486B | 计算用月营业天数（calc.revenue.operating_days） | [来源:computed] computed | 30 | 天/月 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 计算用月营业天数 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-1831D5FB |
| EV-3D9591C9 | 人工 +10%月净现金流变动（sensitivity.labor_plus_10.delta_monthly_net_cashflow） | [来源:computed] computed | -920 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后月净现金流 - 基准月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-D0FD8431, EV-87186BD8 |
| EV-3F41D7FC | 乐观情景月净现金流（calc.scenario.optimistic.monthly_net_cashflow） | [来源:computed] computed | 75,300.88 | 元/月 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 月营业额 - 月度固定现金成本 - 月变动成本 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-46EA2DA3, EV-80C30036, EV-E2F643F2, EV-4F02BF02 |
| EV-409C698F | 月度成本·管理费（assumption.monthly_management_fee） | [来源:assumption] assumption | 300 | 元/月 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "monthly_management_fee", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；折旧摊销按（装修+设备）÷折旧年限÷12 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-40CF31DD | 反事实月净现金流变动（sensitivity.counterfactual.delta_monthly_net_cashflow） | [来源:computed] computed | 413.44 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 反事实后月净现金流 - 基准月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-D0FD8431, EV-737E3954 |
| EV-43463FE6 | 客流规模加权得分（score.component.traffic.weighted） | [来源:computed] computed | 22 | 分 | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 加权得分 = 组件得分 × 权重 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-BC355BED, EV-64B3D94E |
| EV-4507F0C8 | 可达圈加权得分（score.component.reachability.weighted） | [来源:computed] computed | 7.03 | 分 | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 加权得分 = 组件得分 × 权重 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-86F88A47, EV-E4683ADF |
| EV-455D2557 | 人工 +10%回本周期变动（sensitivity.labor_plus_10.delta_payback_months） | [来源:computed] computed | 0.08 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后回本周期 - 基准回本周期（正数表示回本变慢） | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-45875EBB | 租金 +10%综合评分变动（sensitivity.rent_plus_10.delta_total_score） | [来源:computed] computed | 0 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后综合评分 - 基准综合评分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-4F9006B5, EV-05625068 |
| EV-463422B2 | 客单价 -5%后回本周期（sensitivity.avg_ticket_minus_5.new_payback_months） | [来源:computed] computed | 5.71 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1", "new_value": 17.1, "parameter": "avg_ticket"} | 单因子扰动后重算的回本周期 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-46EA2DA3 | 乐观情景月营业额（calc.scenario.optimistic.monthly_revenue） | [来源:computed] computed | 168,949.80 | 元/月 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 情景月营业额 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-B5BCD979 |
| EV-4811BBE2 | 乐观情景回本周期（calc.scenario.optimistic.payback_months） | [来源:computed] computed | 4.26 | 个月 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 一次性投入合计 ÷ 情景月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-3F41D7FC, EV-C59B8897 |
| EV-485EDE54 | 敏感性扰动·食材成本率 +3pct（sensitivity.cogs_plus_3pct.label） | [来源:assumption] assumption | 食材成本率 +3pct | — | engine_config.sensitivity.perturbations | {"config_version": "2026.12-v1", "key": "cogs_plus_3pct"} | 配置的单因子扰动 | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-48F9DD2C | 方案版本号（meta.version_no） | [来源:computed] computed | 1 | 版本 | — | {"config_version": "2026.12-v1"} | 本次测算生成的方案版本号 | 2026-12-26T12:29:48+00:00 | 1.0 | — |
| EV-4AA1C2BF | 消费水平原始指标（score.component.consumption.raw） | [来源:computed] computed | 1.25 | — | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 评分组件原始指标 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-4ABE41C4 | 风险偏好加权月营业额（revenue.risk_weighted_monthly_revenue） | [来源:computed] computed | 135,587.25 | 元/月 | — | {"config_version": "2026.12-v1", "risk_preference": "conservative"} | 风险偏好加权月营业额 = Σ 情景权重 × 情景月营业额；仅用于风险展示，不替代区间 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-B5BCD979, EV-A975A3E5, EV-062EA2C1, EV-E2E4066B, EV-AFA5F63F, EV-0E667834 |
| EV-4F02BF02 | 平台佣金率假设（assumption.platform_fee_ratio_pct） | [来源:assumption] assumption | 6 | % | finance_v2.build_engine_assumptions | {"config_version": "2026.12-v1", "ratio": 0.06} | 平台佣金率=平台佣金÷营收；示例假设 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-4F9006B5 | 综合评分（score.total） | [来源:computed] computed | 81.69 | 分 | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 可加性加权评分 = Σ 组件得分 × 权重 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-43463FE6, EV-A9D5B3AB, EV-510F2FB4, EV-4507F0C8, EV-9AA3E057, EV-CDC9EB1F |
| EV-4FABD418 | 敏感性扰动·日均单量 -20%（sensitivity.daily_orders_minus_20.label） | [来源:assumption] assumption | 日均单量 -20% | — | engine_config.sensitivity.perturbations | {"config_version": "2026.12-v1", "key": "daily_orders_minus_20"} | 配置的单因子扰动 | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-505C83AB | 中性情景日均单量（revenue.scenario.neutral.daily_orders） | [来源:computed] computed | 265.14 | 单/日 | — | {"config_version": "2026.12-v1"} | 基准日均单量 × 面积修正 × 位置修正 × 情景系数；区间估算非确定承诺 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-7FCBBA40, EV-12185005, EV-FAFA314A, EV-6E7F210D |
| EV-50AAE2AF | 中性情景月营业额（calc.scenario.neutral.monthly_revenue） | [来源:computed] computed | 143,175.60 | 元/月 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 情景月营业额 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-A975A3E5 |
| EV-510F2FB4 | 消费水平加权得分（score.component.consumption.weighted） | [来源:computed] computed | 14 | 分 | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 加权得分 = 组件得分 × 权重 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-8672A333, EV-2582AC56 |
| EV-51FB1BB1 | 悲观情景月营业额（calc.scenario.pessimistic.monthly_revenue） | [来源:computed] computed | 114,539.40 | 元/月 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 情景月营业额 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-062EA2C1 |
| EV-5260B13D | 客单价 -10%综合评分变动（sensitivity.avg_ticket_minus_10.delta_total_score） | [来源:computed] computed | 0 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后综合评分 - 基准综合评分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-4F9006B5, EV-293D2C5C |
| EV-53382BAD | 情景名称（optimistic）（revenue.scenario.optimistic.label） | [来源:assumption] assumption | 乐观 | — | engine_config.revenue_model.scenario_multipliers | {"config_version": "2026.12-v1"} | 乐观/中性/悲观情景标签 | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-53D4014B | 月营业额（中性）（calc.revenue.monthly_revenue） | [来源:computed] computed | 143,175.60 | 元/月 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 月营业额 = 日营业额 × 月营业天数 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-EC329CB0, EV-3A05486B |
| EV-55A10B06 | 客单价 -5%后综合评分（sensitivity.avg_ticket_minus_5.new_total_score） | [来源:computed] computed | 81.69 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 单因子扰动后重算的加权评分 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-55C42CD2 | 客单价 -5%回本周期变动（sensitivity.avg_ticket_minus_5.delta_payback_months） | [来源:computed] computed | 0.39 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后回本周期 - 基准回本周期（正数表示回本变慢） | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-577EC6C4 | 预算缺口（calc.budget_gap） | [来源:computed] computed | 21,050.00 | 元 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 预算缺口 = max(0, 一次性投入合计 - 总预算) | 2026-12-26T12:29:48+00:00 | 0.9 | EV-C59B8897, EV-AE458B63 |
| EV-57F4507A | 中性情景回本周期（calc.scenario.neutral.payback_months） | [来源:computed] computed | 5.32 | 个月 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 一次性投入合计 ÷ 情景月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-5EC3FD57, EV-C59B8897 |
| EV-58253366 | 客群年龄/画像匹配片段（loc.audience_segments） | [来源:mock] mock | 18-30岁年轻客群 | — | location.get_snapshot | {"config_version": "2026.12-v1", "site_id": "HZ-MALL-01"} | 客群画像标签，仅用于 TGI/年龄匹配判断 | 2026-12-26T12:29:48+00:00 | 0.72 | — |
| EV-583FA454 | 情景名称（pessimistic）（revenue.scenario.pessimistic.label） | [来源:assumption] assumption | 悲观 | — | engine_config.revenue_model.scenario_multipliers | {"config_version": "2026.12-v1"} | 乐观/中性/悲观情景标签 | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-5BD8CA76 | 客单价假设（assumption.avg_ticket） | [来源:assumption] assumption | 18 | 元/单 | finance_v2.build_engine_assumptions | {"config_version": "2026.12-v1"} | 品类示例客单价；用户覆盖优先 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-5C0A352E | 经营经验（profile.experience） | [来源:user] user | 首次开店（新手） | — | — | {"config_version": "2026.12-v1"} | 用户输入/确认的画像字段 | 2026-12-26T12:29:48+00:00 | 0.95 | — |
| EV-5C5AEFA5 | 乐观情景日营业额（revenue.scenario.optimistic.daily_revenue） | [来源:computed] computed | 5,631.66 | 元/日 | — | {"config_version": "2026.12-v1"} | 日均单量 × 客单价 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-BA5F1C21, EV-5BD8CA76 |
| EV-5EC3FD57 | 中性情景月净现金流（calc.scenario.neutral.monthly_net_cashflow） | [来源:computed] computed | 60,351.84 | 元/月 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 月营业额 - 月度固定现金成本 - 月变动成本 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-50AAE2AF, EV-80C30036, EV-E2F643F2, EV-4F02BF02 |
| EV-6078A01A | 月均天级客流指数（loc.traffic_index） | [来源:mock] mock | 150,000.00 | 指数 | location.get_snapshot | {"config_version": "2026.12-v1", "site_id": "HZ-MALL-01"} | 月均天级客流指数为相对指数，不是精确人数，也不是百分比 | 2026-12-26T12:29:48+00:00 | 0.72 | — |
| EV-627D1931 | 一次性投入·转让费（assumption.transfer_fee） | [来源:assumption] assumption | 0 | 元 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "transfer_fee", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；不是品牌真实报价 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-64B3D94E | 客流规模权重（score.component.traffic.weight） | [来源:assumption] assumption | 0.22 | 权重 | engine_config.scoring.weights | {"component": "traffic", "config_version": "2026.12-v1"} | 可加性评分权重（配置化） | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-65D755BB | 日均单量 -20%回本周期变动（sensitivity.daily_orders_minus_20.delta_payback_months） | [来源:computed] computed | 2.02 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后回本周期 - 基准回本周期（正数表示回本变慢） | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-694FF72D | 候选点位编号（profile.site_id） | [来源:user] user | HZ-MALL-01 | — | — | {"config_version": "2026.12-v1"} | 用户输入/定位解析得到的候选点位编号 | 2026-12-26T12:29:48+00:00 | 0.95 | — |
| EV-6976C92A | 品牌（profile.brand） | [来源:user] user | 蜜雪冰城（示例） | — | — | {"config_version": "2026.12-v1"} | 用户输入/确认的品牌（不用于真实品牌报价） | 2026-12-26T12:29:48+00:00 | 0.95 | — |
| EV-6BA44D76 | 食材成本率 +3pct后月净现金流（sensitivity.cogs_plus_3pct.new_monthly_net_cashflow） | [来源:computed] computed | 56,056.58 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1", "new_value": 0.39, "parameter": "cogs_ratio"} | 单因子扰动后重算的月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-6E5DCE74 | 中性情景月会计利润（calc.scenario.neutral.monthly_accounting_profit） | [来源:computed] computed | 58,451.84 | 元/月 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 月营业额 - 月度总成本（含折旧摊销） | 2026-12-26T12:29:48+00:00 | 0.9 | EV-50AAE2AF, EV-817E0AB1, EV-E2F643F2, EV-4F02BF02 |
| EV-6E7F210D | 中性情景系数（revenue.scenario.neutral.multiplier） | [来源:assumption] assumption | 1 | 倍 | engine_config.revenue_model.scenario_multipliers | {"config_version": "2026.12-v1", "scenario": "neutral"} | 配置的情景区间系数 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-6F1DFFA3 | 位置因子·车流/热力（revenue.factor.vitality） | [来源:computed] computed | 1.105 | 倍 | — | {"config_version": "2026.12-v1", "weight": 0.12} | 位置修正因子的加权项：权重 0.12；网格热力指数仅作相对比较，不是人数或占比；车流指数为相对指数，不是精确车辆数 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-9622C1DE, EV-97FB3EFB |
| EV-6F41DDD9 | 客流规模原始指标（score.component.traffic.raw） | [来源:computed] computed | 1.4286 | — | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 评分组件原始指标 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-71FE73AB | 位置因子·客流规模（revenue.factor.traffic） | [来源:computed] computed | 1.4286 | 倍 | — | {"config_version": "2026.12-v1", "weight": 0.28} | 位置修正因子的加权项：权重 0.28；点位月均天级客流指数 ÷ 城市基准指数；指数是相对指数，不是精确人数，也不是百分比 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-E13B46AB |
| EV-73738240 | 日均单量 -10%后月净现金流（sensitivity.daily_orders_minus_10.new_monthly_net_cashflow） | [来源:computed] computed | 52,048.92 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1", "new_value": 238.63, "parameter": "daily_orders"} | 单因子扰动后重算的月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-737E3954 | 反事实后月净现金流（sensitivity.counterfactual.new_monthly_net_cashflow） | [来源:computed] computed | 60,765.28 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 反事实后重算的月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-74D2025C | 一次性投入·品牌保证金（assumption.deposit） | [来源:assumption] assumption | 10,000.00 | 元 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "deposit", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；不是品牌真实报价 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-76F286D2 | 一次性投入·证照/培训（assumption.license_training） | [来源:assumption] assumption | 5,000.00 | 元 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "license_training", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；不是品牌真实报价 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-775FCDD9 | 盈亏平衡日营业额（calc.breakeven_daily_revenue） | [来源:computed] computed | 1,413.22 | 元/日 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 盈亏平衡日营业额 = 月度固定成本（含折旧摊销）÷ 边际贡献率 ÷ 月营业天数 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-817E0AB1, EV-9DB070F9, EV-3A05486B |
| EV-7849EE9F | 客群匹配权重（score.component.audience.weight） | [来源:assumption] assumption | 0.16 | 权重 | engine_config.scoring.weights | {"component": "audience", "config_version": "2026.12-v1"} | 可加性评分权重（配置化） | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-78E8A1E5 | 回本周期阈值（风险偏好）（score.payback_threshold_months） | [来源:assumption] assumption | 24 | 个月 | engine_config.scoring.verdict_thresholds | {"config_version": "2026.12-v1", "risk_preference": "conservative"} | 当前风险偏好允许的回本周期上限；超过则不能评为推荐 | 2026-12-26T12:29:48+00:00 | 0.75 | — |
| EV-7970FA0A | 月会计利润（含折旧摊销）（calc.monthly_accounting_profit） | [来源:computed] computed | 58,451.84 | 元/月 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 月会计利润 = 月营业额 - 月度总成本（含折旧摊销） | 2026-12-26T12:29:48+00:00 | 0.9 | EV-53D4014B, EV-225CB3DD |
| EV-7FCBBA40 | 基准日均单量（品类×店型）（assumption.base_daily_orders） | [来源:assumption] assumption | 225 | 单/日 | engine_config.revenue_model.base_daily_orders | {"category": "tea", "config_version": "2026.12-v1", "store_type": "mall"} | 配置的示例基准日均单量，用于区间估算的起点，不是订单承诺 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-80C30036 | 月度固定现金成本（不含折旧摊销）（calc.monthly_fixed_cash_total） | [来源:computed] computed | 22,690.00 | 元/月 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 月度固定现金成本 = 月度固定成本 - 折旧摊销 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-817E0AB1, EV-35252081 |
| EV-80C95E2A | 反事实前位置修正系数（sensitivity.counterfactual.old_location_factor） | [来源:computed] computed | 1.1784 | 倍 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 反事实前的位置修正系数 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-FAFA314A |
| EV-8103B41C | 财务回报（回本与预算）原始指标（score.component.financial.raw） | [来源:computed] computed | 5.32 | — | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 评分组件原始指标 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-817E0AB1 | 月度固定成本合计（含折旧摊销）（calc.monthly_fixed_total） | [来源:computed] computed | 24,590.00 | 元/月 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 月度固定成本 = 租金+人工+水电+杂费及物业+折旧摊销+管理费+营销 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-C80FF404, EV-DAC97044, EV-DEBCED6E, EV-D2D186D5, EV-35252081, EV-409C698F, EV-DD265357 |
| EV-81B4149E | 乐观情景系数（revenue.scenario.optimistic.multiplier） | [来源:assumption] assumption | 1.18 | 倍 | engine_config.revenue_model.scenario_multipliers | {"config_version": "2026.12-v1", "scenario": "optimistic"} | 配置的情景区间系数 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-82C0E47F | 位置数据置信度（loc.data_confidence） | [来源:mock] mock | 0.72 | 0–1 | location.get_snapshot | {"config_version": "2026.12-v1", "site_id": "HZ-MALL-01"} | 位置数据源对当前点位数据完整度与可靠性的主观置信度（示例/适配器评估） | 2026-12-26T12:29:48+00:00 | 0.72 | — |
| EV-83E38C6B | 一次性投入·首批原料（assumption.first_stock） | [来源:assumption] assumption | 15,000.00 | 元 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "first_stock", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；不是品牌真实报价 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-841304D6 | 商圈（profile.business_area） | [来源:user] user | 湖滨商圈 | — | — | {"config_version": "2026.12-v1"} | 用户输入/确认的商圈 | 2026-12-26T12:29:48+00:00 | 0.95 | — |
| EV-85A73502 | 直接竞品数量（同品类POI）（loc.direct_competitors） | [来源:mock] mock | 14 | 条 | location.get_snapshot | {"config_version": "2026.12-v1", "site_id": "HZ-MALL-01"} | 直接竞品=同品类点位记录数，POI 数量可能包含商场分区，不等同于独立门店数 | 2026-12-26T12:29:48+00:00 | 0.72 | — |
| EV-8672A333 | 消费水平得分（score.component.consumption.score） | [来源:computed] computed | 100 | 分 | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 按配置零分点/满分点线性归一化到 0–100，财务组件含预算缺口扣分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-9C519E1F |
| EV-86B5F5E5 | 位置因子·客群年龄/TGI 匹配（revenue.factor.audience） | [来源:computed] computed | 1.35 | 倍 | — | {"config_version": "2026.12-v1", "weight": 0.14} | 位置修正因子的加权项：权重 0.14；TGI = 区域占比 ÷ 城市占比，1 为城市基准，不是百分比；目标客群关键词匹配仅作小幅加分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-A93B96F3, EV-58253366 |
| EV-86F88A47 | 可达圈得分（score.component.reachability.score） | [来源:computed] computed | 70.31 | 分 | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 按配置零分点/满分点线性归一化到 0–100，财务组件含预算缺口扣分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-F0F91B99 |
| EV-87186BD8 | 人工 +10%后月净现金流（sensitivity.labor_plus_10.new_monthly_net_cashflow） | [来源:computed] computed | 59,431.84 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1", "new_value": 10120.0, "parameter": "monthly_labor"} | 单因子扰动后重算的月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-89492115 | 店型（profile.store_type） | [来源:user] user | 商场店 | — | — | {"config_version": "2026.12-v1"} | 用户输入/确认的店型 | 2026-12-26T12:29:48+00:00 | 0.95 | — |
| EV-89788143 | 月食材成本（calc.cogs_cost） | [来源:computed] computed | 51,543.22 | 元/月 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 月食材成本 = 月营业额 × 食材成本率 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-53D4014B, EV-E2F643F2 |
| EV-8E707991 | 候选点位名称（loc.site_name） | [来源:mock] mock | 杭州湖滨商圈·某购物中心（示例点位） | — | location.get_snapshot | {"config_version": "2026.12-v1", "site_id": "HZ-MALL-01"} | 示例/数据源提供的点位名称 | 2026-12-26T12:29:48+00:00 | 0.72 | — |
| EV-8E7A40C7 | 客单价 -10%后月净现金流（sensitivity.avg_ticket_minus_10.new_monthly_net_cashflow） | [来源:computed] computed | 52,047.69 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1", "new_value": 16.2, "parameter": "avg_ticket"} | 单因子扰动后重算的月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-8E9781D2 | 配置版本（meta.config_version） | [来源:assumption] assumption | 2026.12-v1 | — | stage2_config.load_engine_config | {"config_version": "2026.12-v1"} | 权重、阈值、假设来自版本化配置文件 engine_config.json | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-925BC9DD | 盈亏平衡日均单量（calc.breakeven_daily_orders） | [来源:computed] computed | 78.51 | 单/日 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 盈亏平衡日均单量 = 月度固定成本（含折旧摊销）÷ 边际贡献率 ÷ 月营业天数 ÷ 客单价 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-817E0AB1, EV-9DB070F9, EV-3A05486B, EV-EDA28AAF |
| EV-93CFE738 | 日均单量 -20%后月净现金流（sensitivity.daily_orders_minus_20.new_monthly_net_cashflow） | [来源:computed] computed | 43,742.86 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1", "new_value": 212.11, "parameter": "daily_orders"} | 单因子扰动后重算的月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-9405E85C | 人工 +10%综合评分变动（sensitivity.labor_plus_10.delta_total_score） | [来源:computed] computed | 0 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后综合评分 - 基准综合评分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-4F9006B5, EV-D3DB57E0 |
| EV-9622C1DE | 网格热力指数峰值（loc.heatmap_max） | [来源:mock] mock | 100 | 热力指数（相对） | location.get_snapshot | {"config_version": "2026.12-v1", "site_id": "HZ-MALL-01"} | 网格热力指数仅作空间相对比较，不是人数或占比 | 2026-12-26T12:29:48+00:00 | 0.72 | — |
| EV-964D6C73 | 月平台佣金（calc.platform_commission） | [来源:computed] computed | 8,590.54 | 元/月 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 月平台佣金 = 月营业额 × 平台佣金率 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-53D4014B, EV-4F02BF02 |
| EV-97060227 | 敏感性扰动·日均单量 -10%（sensitivity.daily_orders_minus_10.label） | [来源:assumption] assumption | 日均单量 -10% | — | engine_config.sensitivity.perturbations | {"config_version": "2026.12-v1", "key": "daily_orders_minus_10"} | 配置的单因子扰动 | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-97FB3EFB | 车流指数（loc.vehicle_index） | [来源:mock] mock | 1,446,230.00 | 指数 | location.get_snapshot | {"config_version": "2026.12-v1", "site_id": "HZ-MALL-01"} | 车流指数为相对指数，不是精确车辆数，也不是百分比 | 2026-12-26T12:29:48+00:00 | 0.72 | — |
| EV-9AA3E057 | 客群匹配加权得分（score.component.audience.weighted） | [来源:computed] computed | 16 | 分 | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 加权得分 = 组件得分 × 权重 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-249AEB77, EV-7849EE9F |
| EV-9C519E1F | 位置因子·消费水平（revenue.factor.consumption） | [来源:computed] computed | 1.25 | 倍 | — | {"config_version": "2026.12-v1", "weight": 0.14} | 位置修正因子的加权项：权重 0.14；消费等级为相对分级，不是绝对消费金额 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-9E6DC52A |
| EV-9DB070F9 | 变动成本率合计（calc.variable_ratio_pct） | [来源:computed] computed | 42 | % | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 变动成本率 = 食材成本率 + 平台佣金率 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-E2F643F2, EV-4F02BF02 |
| EV-9E6DC52A | 消费等级（相对分级）（loc.consumption_level） | [来源:mock] mock | 8 | 级 | location.get_snapshot | {"config_version": "2026.12-v1", "site_id": "HZ-MALL-01"} | 消费等级为相对分级，不是绝对消费金额 | 2026-12-26T12:29:48+00:00 | 0.72 | — |
| EV-A241E188 | 预算使用率（calc.budget_utilization_pct） | [来源:computed] computed | 107.02 | % | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 预算使用率 = 一次性投入合计 ÷ 总预算 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-C59B8897, EV-AE458B63 |
| EV-A3190492 | 一次性投入·开业营销（assumption.opening_marketing） | [来源:assumption] assumption | 10,000.00 | 元 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "opening_marketing", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；不是品牌真实报价 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-A46092A3 | 日均单量 -20%后回本周期（sensitivity.daily_orders_minus_20.new_payback_months） | [来源:computed] computed | 7.34 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1", "new_value": 212.11, "parameter": "daily_orders"} | 单因子扰动后重算的回本周期 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-A855732F | 客单价 -5%综合评分变动（sensitivity.avg_ticket_minus_5.delta_total_score） | [来源:computed] computed | 0 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后综合评分 - 基准综合评分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-4F9006B5, EV-55A10B06 |
| EV-A93B96F3 | 核心客群TGI（loc.audience_tgi） | [来源:mock] mock | 1.32 | TGI | location.get_snapshot | {"config_version": "2026.12-v1", "site_id": "HZ-MALL-01"} | TGI = 区域占比 ÷ 城市占比，1 为城市基准，不是百分比 | 2026-12-26T12:29:48+00:00 | 0.72 | — |
| EV-A975A3E5 | 中性情景月营业额（revenue.scenario.neutral.monthly_revenue） | [来源:computed] computed | 143,175.60 | 元/月 | — | {"config_version": "2026.12-v1"} | 日营业额 × 月营业天数 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-B85B3A6C, EV-1831D5FB |
| EV-A9D5B3AB | 竞争与配套加权得分（score.component.competition.weighted） | [来源:computed] computed | 7.66 | 分 | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 加权得分 = 组件得分 × 权重 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-35E5555B, EV-DA8C376D |
| EV-AB318D52 | 月变动成本合计（calc.variable_total） | [来源:computed] computed | 60,133.76 | 元/月 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 月变动成本 = 食材成本 + 平台佣金 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-89788143, EV-964D6C73 |
| EV-AB8DD95A | 计算用日均单量（中性）（calc.revenue.daily_orders） | [来源:computed] computed | 265.14 | 单/日 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 中性情景日均单量（若用户显式覆盖则以覆盖值为准） | 2026-12-26T12:29:48+00:00 | 0.9 | EV-505C83AB |
| EV-AC627347 | 租金 +10%后回本周期（sensitivity.rent_plus_10.new_payback_months） | [来源:computed] computed | 5.39 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1", "new_value": 8580.0, "parameter": "monthly_rent"} | 单因子扰动后重算的回本周期 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-AD4D1CE8 | 候选点位编号（loc.site_id） | [来源:mock] mock | HZ-MALL-01 | — | location.get_snapshot | {"config_version": "2026.12-v1", "site_id": "HZ-MALL-01"} | 候选点位标识 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-ADDB85AC | 悲观情景计算日均单量（calc.scenario.pessimistic.daily_orders） | [来源:computed] computed | 212.11 | 单/日 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 情景日均单量 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-BE5A9F06 |
| EV-AE458B63 | 总预算（profile.budget） | [来源:user] user | 300,000.00 | 元 | — | {"config_version": "2026.12-v1"} | 用户输入/确认的总预算 | 2026-12-26T12:29:48+00:00 | 0.95 | — |
| EV-AFA5F63F | 中性情景权重（conservative）（revenue.scenario_weights.neutral） | [来源:assumption] assumption | 0.45 | 权重 | engine_config.profile_adjustments.risk_preference.scenario_weights | {"config_version": "2026.12-v1", "risk_preference": "conservative"} | 按风险偏好配置的三档情景权重；保守型提高悲观情景权重，权重合计为 1 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-B09910D6 | 需求型配套因子（revenue.demand_support_factor） | [来源:computed] computed | 1.12 | 倍 | — | {"config_version": "2026.12-v1"} | 需求型配套点位数量带来的小幅需求提升，封顶于配置上限 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-B5E7B86F |
| EV-B3A1129F | 店型面积（profile.area_sqm） | [来源:user] user | 30 | ㎡ | — | {"config_version": "2026.12-v1"} | 用户输入/确认的店铺面积 | 2026-12-26T12:29:48+00:00 | 0.95 | — |
| EV-B487ACF9 | 日均单量 -10%后回本周期（sensitivity.daily_orders_minus_10.new_payback_months） | [来源:computed] computed | 6.17 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1", "new_value": 238.63, "parameter": "daily_orders"} | 单因子扰动后重算的回本周期 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-B5BCD979 | 乐观情景月营业额（revenue.scenario.optimistic.monthly_revenue） | [来源:computed] computed | 168,949.80 | 元/月 | — | {"config_version": "2026.12-v1"} | 日营业额 × 月营业天数 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-5C5AEFA5, EV-1831D5FB |
| EV-B5E7B86F | 需求型配套点位数量（loc.demand_support_count） | [来源:mock] mock | 30 | 条 | location.get_snapshot | {"config_version": "2026.12-v1", "site_id": "HZ-MALL-01"} | 需求型配套=配置的互补品类点位数量，仅表示需求带动，不当作直接竞争；POI 可能含商场分区 | 2026-12-26T12:29:48+00:00 | 0.72 | — |
| EV-B85B3A6C | 中性情景日营业额（revenue.scenario.neutral.daily_revenue） | [来源:computed] computed | 4,772.52 | 元/日 | — | {"config_version": "2026.12-v1"} | 日均单量 × 客单价 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-505C83AB, EV-5BD8CA76 |
| EV-BA5F1C21 | 乐观情景日均单量（revenue.scenario.optimistic.daily_orders） | [来源:computed] computed | 312.87 | 单/日 | — | {"config_version": "2026.12-v1"} | 基准日均单量 × 面积修正 × 位置修正 × 情景系数；区间估算非确定承诺 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-7FCBBA40, EV-12185005, EV-FAFA314A, EV-81B4149E |
| EV-BABC40C6 | 风险偏好（profile.risk_preference） | [来源:user] user | 保守型 | — | — | {"config_version": "2026.12-v1"} | 用户输入/确认的画像字段 | 2026-12-26T12:29:48+00:00 | 0.95 | — |
| EV-BC355BED | 客流规模得分（score.component.traffic.score） | [来源:computed] computed | 100 | 分 | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 按配置零分点/满分点线性归一化到 0–100，财务组件含预算缺口扣分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-71FE73AB |
| EV-BE2F144C | 悲观情景系数（revenue.scenario.pessimistic.multiplier） | [来源:assumption] assumption | 0.8 | 倍 | engine_config.revenue_model.scenario_multipliers | {"config_version": "2026.12-v1", "scenario": "pessimistic"} | 配置的情景区间系数 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-BE5A9F06 | 悲观情景日均单量（revenue.scenario.pessimistic.daily_orders） | [来源:computed] computed | 212.11 | 单/日 | — | {"config_version": "2026.12-v1"} | 基准日均单量 × 面积修正 × 位置修正 × 情景系数；区间估算非确定承诺 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-7FCBBA40, EV-12185005, EV-FAFA314A, EV-BE2F144C |
| EV-BE76507D | 步行十分钟可达面积（loc.walk_area_sqkm） | [来源:mock] mock | 0.85 | km² | location.get_snapshot | {"config_version": "2026.12-v1", "site_id": "HZ-MALL-01"} | 可达圈按中心点与出行条件查询，不按月份统计；面积为平方公里 | 2026-12-26T12:29:48+00:00 | 0.72 | — |
| EV-C0273C61 | 客单价 -10%月净现金流变动（sensitivity.avg_ticket_minus_10.delta_monthly_net_cashflow） | [来源:computed] computed | -8,304.15 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后月净现金流 - 基准月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-D0FD8431, EV-8E7A40C7 |
| EV-C2570F23 | 日均单量 -10%月净现金流变动（sensitivity.daily_orders_minus_10.delta_monthly_net_cashflow） | [来源:computed] computed | -8,302.92 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后月净现金流 - 基准月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-D0FD8431, EV-73738240 |
| EV-C30D4161 | 日均单量 -20%后综合评分（sensitivity.daily_orders_minus_20.new_total_score） | [来源:computed] computed | 81.69 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 单因子扰动后重算的加权评分 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-C59B8897 | 一次性投入合计（calc.one_time_total） | [来源:computed] computed | 321,050.00 | 元 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 一次性投入合计 = 十项一次性投入之和（含可退保证金与押金，明细见报告） | 2026-12-26T12:29:48+00:00 | 0.9 | EV-F535A177, EV-74D2025C, EV-0F093E53, EV-DA25C4A8, EV-83E38C6B, EV-76F286D2, EV-A3190492, EV-627D1931, EV-30031EF6, EV-F2D97EB2 |
| EV-C80FF404 | 月度成本·租金（assumption.monthly_rent） | [来源:mock] mock | 7,800.00 | 元/月 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "monthly_rent", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；折旧摊销按（装修+设备）÷折旧年限÷12 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-C8335EDF | 预算剩余（为负表示缺口）（calc.budget_remaining） | [来源:computed] computed | -21,050.00 | 元 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 预算剩余 = 总预算 - 一次性投入合计 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-C59B8897, EV-AE458B63 |
| EV-CA096B44 | 静态回本周期（月）（calc.payback_months） | [来源:computed] computed | 5.32 | 个月 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 回本周期 = 一次性投入合计 ÷ 月净现金流（现金口径） | 2026-12-26T12:29:48+00:00 | 0.9 | EV-C59B8897, EV-D0FD8431 |
| EV-CDC9EB1F | 财务回报（回本与预算）加权得分（score.component.financial.weighted） | [来源:computed] computed | 15 | 分 | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 加权得分 = 组件得分 × 权重 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-229F372F, EV-DCA7BECD |
| EV-D0FD8431 | 月净现金流（calc.monthly_net_cashflow） | [来源:computed] computed | 60,351.84 | 元/月 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 月净现金流 = 月营业额 - 月度固定现金成本（不含折旧摊销）- 月变动成本 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-53D4014B, EV-80C30036, EV-AB318D52 |
| EV-D1E32C9D | 悲观情景月净现金流（calc.scenario.pessimistic.monthly_net_cashflow） | [来源:computed] computed | 43,742.86 | 元/月 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 月营业额 - 月度固定现金成本 - 月变动成本 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-51FB1BB1, EV-80C30036, EV-E2F643F2, EV-4F02BF02 |
| EV-D2D186D5 | 月度成本·杂费及物业（assumption.monthly_misc） | [来源:assumption] assumption | 1,550.00 | 元/月 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "monthly_misc", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；折旧摊销按（装修+设备）÷折旧年限÷12 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-D3DB57E0 | 人工 +10%后综合评分（sensitivity.labor_plus_10.new_total_score） | [来源:computed] computed | 81.69 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 单因子扰动后重算的加权评分 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-D57CCA93 | 直接竞品竞争因子（revenue.direct_competition_factor） | [来源:computed] computed | 0.7125 | 倍 | — | {"config_version": "2026.12-v1"} | 直接竞品数量超过基准的扣减 × 同品牌扣减；不含需求型配套 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-85A73502, EV-04B68731 |
| EV-D841F9AE | 反事实前中性日均单量（sensitivity.counterfactual.old_neutral_daily_orders） | [来源:computed] computed | 265.14 | 单/日 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 反事实前中性日均单量 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-505C83AB |
| EV-DA25C4A8 | 一次性投入·设备（assumption.equipment） | [来源:assumption] assumption | 60,000.00 | 元 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "equipment", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；不是品牌真实报价 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-DA8C376D | 竞争与配套权重（score.component.competition.weight） | [来源:assumption] assumption | 0.18 | 权重 | engine_config.scoring.weights | {"component": "competition", "config_version": "2026.12-v1"} | 可加性评分权重（配置化） | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-DAC97044 | 月度成本·人工（assumption.monthly_labor） | [来源:assumption] assumption | 9,200.00 | 元/月 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "monthly_labor", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；折旧摊销按（装修+设备）÷折旧年限÷12 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-DAD3812C | 城市（profile.city） | [来源:user] user | 杭州 | — | — | {"config_version": "2026.12-v1"} | 用户输入/确认的城市 | 2026-12-26T12:29:48+00:00 | 0.95 | — |
| EV-DAEF9112 | 敏感性扰动·客单价 -5%（sensitivity.avg_ticket_minus_5.label） | [来源:assumption] assumption | 客单价 -5% | — | engine_config.sensitivity.perturbations | {"config_version": "2026.12-v1", "key": "avg_ticket_minus_5"} | 配置的单因子扰动 | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-DCA7BECD | 财务回报（回本与预算）权重（score.component.financial.weight） | [来源:assumption] assumption | 0.2 | 权重 | engine_config.scoring.weights | {"component": "financial", "config_version": "2026.12-v1"} | 可加性评分权重（配置化） | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-DD265357 | 月度成本·营销（assumption.monthly_marketing） | [来源:assumption] assumption | 3,000.00 | 元/月 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "monthly_marketing", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；折旧摊销按（装修+设备）÷折旧年限÷12 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-DD667384 | 选址结论（score.verdict） | [来源:computed] computed | 需谨慎评估 | — | scoring_v2.score_site | {"verdict": "cautious"} | 综合评分、回本周期、预算缺口与风险偏好阈值共同决定；不代替用户投资决策 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-DEBCED6E | 月度成本·水电（assumption.monthly_utilities） | [来源:assumption] assumption | 840 | 元/月 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "monthly_utilities", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；折旧摊销按（装修+设备）÷折旧年限÷12 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-E1194918 | 位置数据来源（loc.data_source） | [来源:mock] mock | mock | — | location.get_snapshot | {"config_version": "2026.12-v1", "site_id": "HZ-MALL-01"} | mock=示例/模拟数据；mcp=云睿 MCP 查询数据 | 2026-12-26T12:29:48+00:00 | 0.72 | — |
| EV-E13B46AB | 客流倍数（点位指数÷城市基准）（revenue.traffic_ratio） | [来源:computed] computed | 1.4286 | 倍 | — | {"config_version": "2026.12-v1"} | 相对倍数，不是人数 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-6078A01A, EV-1C8C4A0B |
| EV-E164F67A | 风险偏好加权日均单量（revenue.risk_weighted_daily_orders） | [来源:computed] computed | 251.09 | 单/日 | — | {"config_version": "2026.12-v1", "risk_preference": "conservative"} | 风险偏好加权日均单量 = Σ 情景权重 × 情景日均单量；仅用于风险展示，不替代区间 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-BA5F1C21, EV-505C83AB, EV-BE5A9F06, EV-E2E4066B, EV-AFA5F63F, EV-0E667834 |
| EV-E2016372 | 客群匹配原始指标（score.component.audience.raw） | [来源:computed] computed | 1.35 | — | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 评分组件原始指标 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-E2CAEE4D | 客单价 -10%回本周期变动（sensitivity.avg_ticket_minus_10.delta_payback_months） | [来源:computed] computed | 0.85 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后回本周期 - 基准回本周期（正数表示回本变慢） | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-E2CD785E | 反事实后位置修正系数（sensitivity.counterfactual.new_location_factor） | [来源:computed] computed | 1.1843 | 倍 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 直接竞品减少后重算的位置修正系数 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-17D3571C |
| EV-E2E4066B | 乐观情景权重（conservative）（revenue.scenario_weights.optimistic） | [来源:assumption] assumption | 0.15 | 权重 | engine_config.profile_adjustments.risk_preference.scenario_weights | {"config_version": "2026.12-v1", "risk_preference": "conservative"} | 按风险偏好配置的三档情景权重；保守型提高悲观情景权重，权重合计为 1 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-E2F643F2 | 食材成本率假设（assumption.cogs_ratio_pct） | [来源:assumption] assumption | 36 | % | finance_v2.build_engine_assumptions | {"config_version": "2026.12-v1", "ratio": 0.36} | 食材成本率=食材成本÷营收；示例品类假设 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-E4683ADF | 可达圈权重（score.component.reachability.weight） | [来源:assumption] assumption | 0.1 | 权重 | engine_config.scoring.weights | {"component": "reachability", "config_version": "2026.12-v1"} | 可加性评分权重（配置化） | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-E4F7D289 | 可达圈原始指标（score.component.reachability.raw） | [来源:computed] computed | 1.0625 | — | scoring_v2.score_site | {"config_version": "2026.12-v1"} | 评分组件原始指标 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-E8804825 | 食材成本率 +3pct回本周期变动（sensitivity.cogs_plus_3pct.delta_payback_months） | [来源:computed] computed | 0.41 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后回本周期 - 基准回本周期（正数表示回本变慢） | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-E8F6CDF8 | 反事实回本周期变动（sensitivity.counterfactual.delta_payback_months） | [来源:computed] computed | -0.04 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 反事实后回本周期 - 基准回本周期（负数表示回本缩短） | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-E9CF871A | 情景名称（neutral）（revenue.scenario.neutral.label） | [来源:assumption] assumption | 中性 | — | engine_config.revenue_model.scenario_multipliers | {"config_version": "2026.12-v1"} | 乐观/中性/悲观情景标签 | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-EC329CB0 | 日营业额（中性）（calc.revenue.daily_revenue） | [来源:computed] computed | 4,772.52 | 元/日 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 日营业额 = 日均单量 × 客单价 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-AB8DD95A, EV-EDA28AAF |
| EV-EC986C84 | 乐观情景计算日均单量（calc.scenario.optimistic.daily_orders） | [来源:computed] computed | 312.87 | 单/日 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 情景日均单量 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-BA5F1C21 |
| EV-ECB5033D | 反事实后回本周期（sensitivity.counterfactual.new_payback_months） | [来源:computed] computed | 5.28 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 反事实后重算的回本周期 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-ECE63C0C | 谨慎阈值（按画像调整后）（score.threshold_cautious） | [来源:assumption] assumption | 63 | 分 | engine_config.scoring.verdict_thresholds | {"config_version": "2026.12-v1", "experience": "first_timer", "risk_preference": "conservative"} | 风险偏好基础阈值 + 经验阈值调整 | 2026-12-26T12:29:48+00:00 | 0.75 | — |
| EV-EDA28AAF | 计算用客单价（calc.revenue.avg_ticket） | [来源:computed] computed | 18 | 元/单 | finance_v2.compute_financials_v2 | {"config_version": "2026.12-v1"} | 计算用客单价（用户覆盖优先） | 2026-12-26T12:29:48+00:00 | 0.9 | EV-5BD8CA76 |
| EV-EF7570FF | 反事实·直接竞品数量减少 1 家（竞争密度下降）（sensitivity.counterfactual.label） | [来源:assumption] assumption | 直接竞品数量减少 1 家（竞争密度下降） | — | engine_config.sensitivity.counterfactual | {"config_version": "2026.12-v1"} | 配置的反事实情景 | 2026-12-26T12:29:48+00:00 | 0.8 | — |
| EV-F0F91B99 | 位置因子·可达圈（revenue.factor.reachability） | [来源:computed] computed | 1.0625 | 倍 | — | {"config_version": "2026.12-v1", "weight": 0.1} | 位置修正因子的加权项：权重 0.1；可达圈按中心点与出行条件查询，不按月份统计；面积为平方公里 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-BE76507D |
| EV-F1AB524F | 日均单量 -10%综合评分变动（sensitivity.daily_orders_minus_10.delta_total_score） | [来源:computed] computed | 0 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后综合评分 - 基准综合评分 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-4F9006B5, EV-0BE12A92 |
| EV-F23CE358 | 日均单量 -20%月净现金流变动（sensitivity.daily_orders_minus_20.delta_monthly_net_cashflow） | [来源:computed] computed | -16,608.98 | 元/月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 扰动后月净现金流 - 基准月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-D0FD8431, EV-93CFE738 |
| EV-F2D97EB2 | 一次性投入·流动资金（assumption.working_capital） | [来源:assumption] assumption | 113,450.00 | 元 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "working_capital", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；不是品牌真实报价 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-F3473E79 | 悲观情景回本周期（calc.scenario.pessimistic.payback_months） | [来源:computed] computed | 7.34 | 个月 | finance_v2.compute_scenario_financials | {"config_version": "2026.12-v1"} | 一次性投入合计 ÷ 情景月净现金流 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-D1E32C9D, EV-C59B8897 |
| EV-F535A177 | 一次性投入·加盟费（assumption.franchise_fee） | [来源:assumption] assumption | 38,000.00 | 元 | finance_v2.build_engine_assumptions | {"category": "tea", "config_version": "2026.12-v1", "field": "franchise_fee", "store_type": "mall"} | 示例成本假设/位置参考租金/用户显式覆盖；不是品牌真实报价 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-F7971E90 | 流动资金预留月数（画像调整后）（assumption.working_capital_months） | [来源:assumption] assumption | 5 | 个月 | finance_v2.build_engine_assumptions | {"config_version": "2026.12-v1", "profile": {"experience": "first_timer", "involvement": "full_time", "risk_preference": "conservative"}} | 基础月数 + 经验/风险偏好调整，截断到配置上下界 | 2026-12-26T12:29:48+00:00 | 0.65 | — |
| EV-F8A36B59 | 客单价 -10%后回本周期（sensitivity.avg_ticket_minus_10.new_payback_months） | [来源:computed] computed | 6.17 | 个月 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1", "new_value": 16.2, "parameter": "avg_ticket"} | 单因子扰动后重算的回本周期 | 2026-12-26T12:29:48+00:00 | 0.9 | — |
| EV-FAFA314A | 位置修正系数（加权合计）（revenue.location_factor） | [来源:computed] computed | 1.1784 | 倍 | — | {"bounds": [0.65, 1.35], "config_version": "2026.12-v1", "weights": {"audience": 0.14, "competition": 0.22, "consumption": 0.14, "reachability": 0.1, "traffic": 0.28, "vitality": 0.12}} | 按配置权重对六类因子加权求和后截断到配置上下界；相对修正系数，不是预测保证 | 2026-12-26T12:29:48+00:00 | 0.9 | EV-71FE73AB, EV-86B5F5E5, EV-9C519E1F, EV-F0F91B99, EV-28EE005A, EV-6F1DFFA3 |
| EV-FC1A2149 | 食材成本率 +3pct后综合评分（sensitivity.cogs_plus_3pct.new_total_score） | [来源:computed] computed | 81.69 | 分 | sensitivity_v2.analyze_sensitivity | {"config_version": "2026.12-v1"} | 单因子扰动后重算的加权评分 | 2026-12-26T12:29:48+00:00 | 0.9 | — |

---

## 口径与决策声明

- 本报告所有数字来自后端确定性计算与证据库；前端只展示与导出，不自行计算。
- 位置指数为相对指数，不是精确人数；TGI 是相对倍数，不是百分比；POI 数量可能包含商场分区，不等同独立门店数；可达圈不按月份统计。
- Mock 数据为示例/模拟数据，不代表真实商圈经营结果；不构成投资建议，不代替用户作出投资决策。
- 签约前请以品牌方最新招商资料、真实租金合同、实地客流核验与专业意见为准。
