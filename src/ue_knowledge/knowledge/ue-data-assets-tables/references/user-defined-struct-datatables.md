# User-defined structs as DataTable rows

Observed on UE 5.7.4. The existing data-assets-tables material covers C++
`FTableRowBase` tables and asset-manager loading; this page covers
User-Defined Struct (UDS) tables created at editor time.

## Editor accepts UDS row structs

A User-Defined Struct created in the editor works as a DataTable RowStruct
without deriving from `FTableRowBase`; the DataTable asset accepts it and the
rows evaluate in editor and at runtime. The restriction people hit is
tooling, not the engine: a particular programmatic table creator may require
`FTableRowBase` before it will accept a RowStruct. When a script refuses a
UDS, verify the same struct manually in the editor before concluding the
engine rejects it — the difference is the creation path.

## UDS property names carry suffixes

User-defined struct members get internal property names with generated
suffixes (a GUID fragment), so a row's serialized keys do not match the
displayed field name. Consequences:

- never hard-code the suffixed name;
- match fields by a unique prefix (for example the first N characters of the
  display name), and assert the match is unique;
- compare a struct's shape before and after a programmatic edit to confirm
  the same members are addressed (idempotency check).

## Instance-editable variables for level references

When a class stores a reference that must survive on a level instance (a
specific DataTable, or a level-specific asset), the property must be
serialized on instances:

- the property must be marked `CPF_Edit`;
- `CPF_DisableEditOnInstance` and `CPF_DisableEditOnTemplate` must not be set;
- verify by saving and reloading the level, then reading the instance value.

A reference that is only visible in the class defaults saves as null on
instances; the failure looks like data loss after reopen.

## Programmatic table creation checklist

1. Create the row struct (or validate an existing one) and confirm field
   count/types.
2. Create the DataTable asset with that struct, or open the existing asset
   and refuse if the RowStruct differs.
3. Add rows; read each row back by prefix-matched field names.
4. Save, reload the asset, re-read the rows — compare with the pre-write
   snapshot.
5. Only then treat the table as available for gameplay references.

Note for automation authors: a table whose row struct is a UDS may not be
editable through generic property reflection the same way `FTableRowBase`
tables are; prefer the dedicated DataTable editing API where the build
exposes one.
