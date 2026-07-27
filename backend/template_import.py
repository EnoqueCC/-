from __future__ import annotations

import csv
import io
import posixpath
import re
import zipfile
from pathlib import PurePosixPath
from typing import Any
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape


MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 20 * 1024 * 1024
MAX_ROWS = 500

HEADERS = [
    "模板类型*", "模板名称*", "类别", "分组", "说明", "充电口标准", "设备形态", "枪口数量",
    "并发枪数", "功率分配", "功率模块数", "设备最大功率(kW)", "设备最大电流(A)",
    "设备最高电压(V)", "相数", "厂商", "型号", "电池容量(kWh)", "车辆最大功率(kW)",
    "车辆最大电流(A)", "最低电压(V)", "车辆最高电压(V)", "初始SOC(%)", "目标SOC(%)",
    "充电效率", "车载充电机(kW)",
]

HEADER_ALIASES = {
    "模板类型": "kind", "类型": "kind", "kind": "kind",
    "模板名称": "name", "名称": "name", "name": "name",
    "类别": "category", "category": "category", "分组": "group", "group": "group",
    "说明": "description", "描述": "description", "description": "description",
    "充电口标准": "connectorStandard", "接口标准": "connectorStandard", "connectorstandard": "connectorStandard",
    "设备形态": "deviceForm", "deviceform": "deviceForm", "枪口数量": "connectorCount", "connectorcount": "connectorCount",
    "并发枪数": "simultaneousSessions", "simultaneoussessions": "simultaneousSessions",
    "功率分配": "powerDistribution", "powerdistribution": "powerDistribution",
    "功率模块数": "moduleCount", "modulecount": "moduleCount",
    "设备最大功率kw": "powerKw", "设备最大功率": "powerKw", "powerkw": "powerKw",
    "设备最大电流a": "maxCurrentA", "设备最大电流": "maxCurrentA",
    "设备最高电压v": "voltage", "设备最高电压": "voltage", "voltage": "voltage",
    "相数": "phaseCount", "phasecount": "phaseCount", "厂商": "vendor", "vendor": "vendor",
    "型号": "model", "model": "model", "电池容量kwh": "batteryCapacityKwh",
    "电池容量": "batteryCapacityKwh", "batterycapacitykwh": "batteryCapacityKwh",
    "车辆最大功率kw": "maxPowerKw", "车辆最大功率": "maxPowerKw", "maxpowerkw": "maxPowerKw",
    "车辆最大电流a": "vehicleMaxCurrentA", "车辆最大电流": "vehicleMaxCurrentA",
    "最低电压v": "minVoltageV", "最低电压": "minVoltageV", "minvoltagev": "minVoltageV",
    "车辆最高电压v": "maxVoltageV", "车辆最高电压": "maxVoltageV", "maxvoltagev": "maxVoltageV",
    "初始soc": "initialSoc", "initialsoc": "initialSoc", "目标soc": "targetSoc", "targetsoc": "targetSoc",
    "充电效率": "efficiency", "efficiency": "efficiency", "车载充电机kw": "onboardChargerKw",
    "车载充电机": "onboardChargerKw", "onboardchargerkw": "onboardChargerKw",
}

NUMBER_FIELDS = {
    "connectorCount", "simultaneousSessions", "moduleCount", "powerKw", "maxCurrentA", "voltage",
    "phaseCount", "batteryCapacityKwh", "maxPowerKw", "vehicleMaxCurrentA", "minVoltageV",
    "maxVoltageV", "initialSoc", "targetSoc", "efficiency", "onboardChargerKw",
}
INTEGER_FIELDS = {"connectorCount", "simultaneousSessions", "moduleCount", "phaseCount"}
COMMON_FIELDS = {"connectorStandard"}
DEVICE_FIELDS = {
    "deviceForm", "connectorCount", "simultaneousSessions", "powerDistribution", "moduleCount", "powerKw",
    "maxCurrentA", "voltage", "phaseCount", "vendor", "model",
}
VEHICLE_FIELDS = {
    "batteryCapacityKwh", "maxPowerKw", "vehicleMaxCurrentA", "minVoltageV", "maxVoltageV", "initialSoc",
    "targetSoc", "efficiency", "onboardChargerKw",
}


def _header_key(value: Any) -> str:
    text = str(value or "").strip().rstrip("*").lower()
    return re.sub(r"[\s_（）()％%./-]+", "", text)


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _number(value: Any, field: str) -> int | float:
    text = _cell_text(value).replace(",", "")
    try:
        number = float(text)
    except ValueError as exc:
        raise ValueError(f"{field} 必须是数字") from exc
    if field in INTEGER_FIELDS:
        if not number.is_integer():
            raise ValueError(f"{field} 必须是整数")
        return int(number)
    return number


def _kind(value: Any) -> str:
    text = _cell_text(value).lower()
    mapping = {"设备": "device", "设备模板": "device", "device": "device", "车辆": "vehicle", "车辆模板": "vehicle", "vehicle": "vehicle"}
    return mapping.get(text, text)


def _enum(value: Any, field: str) -> str:
    text = _cell_text(value)
    mappings = {
        "deviceForm": {"一体式": "integrated", "分体式": "split", "壁挂式": "wallbox", "移动式": "mobile"},
        "powerDistribution": {"动态共享": "dynamic", "固定均分": "equal", "每枪独立": "independent"},
    }
    return mappings.get(field, {}).get(text, text)


def rows_to_payloads(rows: list[list[Any]]) -> list[dict[str, Any]]:
    if not rows:
        raise ValueError("导入文件没有数据")
    columns: dict[int, str] = {}
    for index, value in enumerate(rows[0]):
        key = HEADER_ALIASES.get(_header_key(value))
        if key:
            columns[index] = key
    required = set(columns.values())
    if "kind" not in required or "name" not in required:
        raise ValueError("导入文件必须包含“模板类型”和“模板名称”列")
    results: list[dict[str, Any]] = []
    for row_number, row in enumerate(rows[1:], start=2):
        if not any(_cell_text(value) for value in row):
            continue
        flat = {field: row[index] if index < len(row) else "" for index, field in columns.items()}
        kind = _kind(flat.get("kind"))
        payload: dict[str, Any] = {
            "kind": kind,
            "name": _cell_text(flat.get("name")),
            "category": _cell_text(flat.get("category")),
            "group": _cell_text(flat.get("group")),
            "description": _cell_text(flat.get("description")),
            "data": {},
        }
        allowed = COMMON_FIELDS | (DEVICE_FIELDS if kind == "device" else VEHICLE_FIELDS if kind == "vehicle" else set())
        errors: list[str] = []
        for field in allowed:
            value = flat.get(field)
            if not _cell_text(value):
                continue
            try:
                target_field = "maxCurrentA" if field == "vehicleMaxCurrentA" else field
                payload["data"][target_field] = _number(value, field) if field in NUMBER_FIELDS else _enum(value, field)
            except ValueError as exc:
                errors.append(str(exc))
        results.append({"row": row_number, "payload": payload, "parseError": "；".join(errors)})
        if len(results) > MAX_ROWS:
            raise ValueError(f"一次最多导入 {MAX_ROWS} 行模板")
    if not results:
        raise ValueError("导入文件没有可识别的数据行")
    return results


def parse_import_file(content: bytes, filename: str) -> list[dict[str, Any]]:
    if not content:
        raise ValueError("请选择要导入的文件")
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("导入文件不能超过 5 MB")
    suffix = PurePosixPath(filename.lower()).suffix
    if suffix == ".csv":
        text = None
        for encoding in ("utf-8-sig", "gb18030"):
            try:
                text = content.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            raise ValueError("CSV 文件编码必须是 UTF-8 或 GB18030")
        return rows_to_payloads(list(csv.reader(io.StringIO(text))))
    if suffix != ".xlsx":
        raise ValueError("仅支持 .xlsx 或 .csv 文件")
    try:
        return rows_to_payloads(_read_xlsx(content))
    except ValueError:
        raise
    except (ET.ParseError, KeyError, IndexError, OSError) as exc:
        raise ValueError("Excel 文件已损坏或格式不正确") from exc


def _read_xlsx(content: bytes) -> list[list[Any]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise ValueError("Excel 文件已损坏或格式不正确") from exc
    with archive:
        if sum(item.file_size for item in archive.infolist()) > MAX_UNCOMPRESSED_BYTES:
            raise ValueError("Excel 解压后内容过大")
        shared: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            shared = ["".join(node.text or "" for node in item.iter() if node.tag.endswith("}t")) for item in root]
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        first_sheet = next((node for node in workbook.iter() if node.tag.endswith("}sheet")), None)
        if first_sheet is None:
            raise ValueError("Excel 文件不包含工作表")
        relation_id = next((value for key, value in first_sheet.attrib.items() if key.endswith("}id")), "")
        relations = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
        target = next((node.attrib.get("Target", "") for node in relations if node.attrib.get("Id") == relation_id), "")
        if not target:
            raise ValueError("无法读取 Excel 的第一个工作表")
        target = target.lstrip("/")
        path = posixpath.normpath(target if target.startswith("xl/") else f"xl/{target}")
        if not path.startswith("xl/"):
            raise ValueError("Excel 工作表路径不合法")
        sheet = ET.fromstring(archive.read(path))
        result: list[list[Any]] = []
        for row in (node for node in sheet.iter() if node.tag.endswith("}row")):
            values: list[Any] = []
            for cell in (node for node in row if node.tag.endswith("}c")):
                reference = cell.attrib.get("r", "A1")
                letters = re.match(r"[A-Z]+", reference)
                column = 0
                for char in (letters.group(0) if letters else "A"):
                    column = column * 26 + ord(char) - 64
                while len(values) < column:
                    values.append("")
                cell_type = cell.attrib.get("t")
                raw = next((node.text or "" for node in cell if node.tag.endswith("}v")), "")
                if cell_type == "inlineStr":
                    value: Any = "".join(node.text or "" for node in cell.iter() if node.tag.endswith("}t"))
                elif cell_type == "s":
                    value = shared[int(raw)] if raw and int(raw) < len(shared) else ""
                elif cell_type == "b":
                    value = raw == "1"
                else:
                    try:
                        value = float(raw) if "." in raw else int(raw)
                    except ValueError:
                        value = raw
                values[column - 1] = value
            result.append(values)
        return result


def build_import_template() -> bytes:
    instructions = [
        ["填写说明", "内容"],
        ["模板类型*", "必填：设备/device 或 车辆/vehicle"],
        ["模板名称*", "必填；同一类型内不可重名"],
        ["设备形态", "一体式、分体式、壁挂式、移动式，或 integrated/split/wallbox/mobile"],
        ["功率分配", "动态共享、固定均分、每枪独立，或 dynamic/equal/independent"],
        ["充电口标准", "GB/T DC、GB/T AC、CCS1、CCS2、CHAdeMO、Type 1、Type 2、NACS、MCS"],
        ["导入限制", f"首个工作表为导入数据；一次最多 {MAX_ROWS} 行，文件不超过 5 MB"],
    ]
    return _build_xlsx([("模板批量导入", [HEADERS]), ("填写说明", instructions)])


def _build_xlsx(sheets: list[tuple[str, list[list[Any]]]]) -> bytes:
    def worksheet(rows: list[list[Any]]) -> str:
        output = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>']
        for row_index, row in enumerate(rows, start=1):
            output.append(f'<row r="{row_index}">')
            for column_index, value in enumerate(row, start=1):
                number = column_index
                letters = ""
                while number:
                    number, remainder = divmod(number - 1, 26)
                    letters = chr(65 + remainder) + letters
                output.append(f'<c r="{letters}{row_index}" t="inlineStr"><is><t>{escape(str(value))}</t></is></c>')
            output.append('</row>')
        output.append('</sheetData></worksheet>')
        return "".join(output)

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        overrides = "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, len(sheets) + 1))
        archive.writestr("[Content_Types].xml", f'<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>{overrides}</Types>')
        archive.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        sheet_nodes = "".join(f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>' for i, (name, _) in enumerate(sheets, start=1))
        archive.writestr("xl/workbook.xml", f'<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>{sheet_nodes}</sheets></workbook>')
        relations = "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1))
        archive.writestr("xl/_rels/workbook.xml.rels", f'<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{relations}</Relationships>')
        for index, (_, rows) in enumerate(sheets, start=1):
            archive.writestr(f"xl/worksheets/sheet{index}.xml", worksheet(rows))
    return buffer.getvalue()
