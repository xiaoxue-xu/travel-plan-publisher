# {TITLE}

## 行程规划

<table class="travel-day-card" style="width:100%; table-layout:fixed; border-collapse:collapse;">
<colgroup><col style="width:70%;"><col style="width:30%;"></colgroup>
<tr>
<th style="background-color:#FFF4CC; text-align:left; padding:9px 12px;">{MM.DD}</th>
<th style="background-color:#E8F3FF; text-align:left; padding:9px 12px;">{WEATHER_OR_CITY_CHAIN}</th>
</tr>
<tr>
<td style="vertical-align:top; padding:10px 12px;">{TIMELINE_ITEMS_WITH_EXECUTION_NOTES}</td>
<td style="vertical-align:top; padding:10px 12px;">{OVERNIGHT_LINE_IF_NEEDED}{APPLICABLE_MEALS_ONE_PER_LINE}{DAILY_TASKS_IF_NEEDED}</td>
</tr>
</table>

{DAY_ROUTE_AND_NAVIGATION_IF_NEEDED}

{FOLDED_ALTERNATIVES_IF_NEEDED}

<section class="travel-tips" style="background-color:#FFF4CC; padding:16px 18px; border-radius:8px;">
<h2>Tips</h2>
<h3>总体路线</h3>
<p>{ROUTE_OVERVIEW}</p>
<h3>为什么这样安排</h3>
{DECISION_REASONS_WITH_TRADEOFFS}
<h3>重要提醒</h3>
{IMPORTANT_NOTICES}
{PLAN_B_SECTION_IF_NEEDED}
<h3>信息核验</h3>
{VERIFICATION_DATE_AND_RECHECK_ITEMS}
</section>

## 地点收集

| 地点 | 地区 | 安排情况 | 适用情境 | 分类 | 标签 | 备注/攻略 | 推荐程度 | 适合时段 | 建议耗时 | 核心体验 | 导航 | 预约情况 | 停车建议 | 图片 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| {PLACE_NAME} | {REGION_IF_USED} | {ROLE_LABEL} | {SUITABILITY_NOTE} | {CATEGORY} | {TAGS} | {NOTES_WITH_SOURCE_LINKS} | {RECOMMENDATION_IF_USED} | {BEST_TIME_IF_USED} | {DURATION_IF_USED} | {EXPERIENCE_IF_USED} | {NAVIGATION_IF_USED} | {RESERVATION_IF_USED} | {PARKING_ADVICE} | {LOCAL_IMAGES_IF_ANY} |

{OPTIONAL_PLACE_IMAGE_BLOCKS}

## check List

{OPTIONAL_CHECKLIST_GROUPING_NOTE}

<table class="travel-checklist" data-layout="3+3+2" style="width:100%; table-layout:fixed; border-collapse:collapse;">
<tr>
<td><strong>❗️ 重要</strong><br><label><input type="checkbox" disabled> {IMPORTANT_ITEM}</label></td>
<td><strong>📱 电子用品</strong><br><label><input type="checkbox" disabled> {ELECTRONICS_ITEM}</label></td>
<td><strong>🦷 日用品</strong><br><label><input type="checkbox" disabled> {DAILY_ITEM}</label></td>
</tr>
<tr>
<td><strong>👕 衣物</strong><br><label><input type="checkbox" disabled> {CLOTHING_ITEM}</label></td>
<td><strong>💊 医药包</strong><br><label><input type="checkbox" disabled> {MEDICAL_ITEM}</label></td>
<td><strong>💄 化妆品</strong><br><label><input type="checkbox" disabled> {COSMETICS_ITEM}</label></td>
</tr>
<tr>
<td><strong>📂 带去</strong><br><label><input type="checkbox" disabled> {BRING_ITEM}</label></td>
<td><strong>🧰 带走</strong><br><label><input type="checkbox" disabled> {TAKE_HOME_ITEM}</label></td>
</tr>
</table>

## 支出

| 项目 | 预估支出 | 实际支出 | 分类 | 创建人 | 状态 | 预订链接 |
|---|---:|---:|---|---|---|---|
| {EXPENSE_ITEM} | {ESTIMATED_AMOUNT_OR_EMPTY} | {ACTUAL_AMOUNT_OR_EMPTY} | {EXPENSE_CATEGORY} | {CREATOR} | {STATUS} | {FLYAI_BOOKING_URL_OR_EMPTY} |

{CURRENCY_AND_EXPENSE_NOTES}
