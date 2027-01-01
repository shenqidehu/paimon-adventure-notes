-- 0009_s3_d（down）：回滚 S3-D 功能闭环新增的全部表（先删子表再删父表，索引随表删除）。
DROP TABLE IF EXISTS grading_points;
DROP TABLE IF EXISTS grading_sessions;
DROP TABLE IF EXISTS practice_answers;
DROP TABLE IF EXISTS practice_sessions;
DROP TABLE IF EXISTS selection_sheet_items;
DROP TABLE IF EXISTS selection_sheets;
DROP TABLE IF EXISTS new_question_types;
DROP TABLE IF EXISTS echo_events;
DROP TABLE IF EXISTS echo_items;
