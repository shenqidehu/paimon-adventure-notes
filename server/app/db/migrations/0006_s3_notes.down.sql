-- 0006_s3_notes（down）：回滚个人笔记与版本历史（先删子表 note_versions，再删 notes；索引随表删除）。
DROP TABLE note_versions;
DROP TABLE notes;
