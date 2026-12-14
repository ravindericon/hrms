import 'package:drift/drift.dart';
import 'package:drift_flutter/drift_flutter.dart';

part 'app_database.g.dart';

/// Offline queue. `payload` is AES-GCM ciphertext (see PayloadCipher); `result` holds the server response
/// for finished items and never contains embeddings.
@DataClassName('OutboxRow')
class OutboxItems extends Table {
  TextColumn get clientUuid => text()();
  TextColumn get kind => text()();
  BlobColumn get payload => blob()();
  TextColumn get state => text().withDefault(const Constant('pending'))();
  IntColumn get attempts => integer().withDefault(const Constant(0))();
  TextColumn get lastError => text().nullable()();
  TextColumn get result => text().nullable()();
  DateTimeColumn get createdAt => dateTime()();
  DateTimeColumn get updatedAt => dateTime()();

  @override
  Set<Column> get primaryKey => {clientUuid};
}

@DriftDatabase(tables: [OutboxItems])
class AppDatabase extends _$AppDatabase {
  AppDatabase([QueryExecutor? executor]) : super(executor ?? driftDatabase(name: 'hrms'));

  @override
  int get schemaVersion => 1;
}
