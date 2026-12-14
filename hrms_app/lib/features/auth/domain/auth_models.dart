/// `/auth/login` -> `user`, `/auth/me`. Show/hide features with [can], never by role name:
/// roles are configurable data on the server.
class AuthUser {
  const AuthUser({
    required this.id,
    required this.name,
    required this.email,
    required this.role,
    required this.roleLabel,
    required this.scopeLevel,
    required this.capabilities,
    required this.scopeGlobal,
    required this.stationIds,
    this.vendorId,
  });

  final String id;
  final String name;
  final String email;
  final String role;
  final String roleLabel;
  final String scopeLevel;
  final Set<String> capabilities;
  final bool scopeGlobal;
  final List<String> stationIds;
  final String? vendorId;

  bool can(String capability) => capabilities.contains(capability);

  factory AuthUser.fromJson(Map<String, dynamic> j) {
    final scope = (j['scope'] as Map?)?.cast<String, dynamic>() ?? const {};
    return AuthUser(
      id: j['id'] as String,
      name: j['name'] as String,
      email: j['email'] as String,
      role: j['role'] as String,
      roleLabel: (j['role_label'] as String?) ?? j['role'] as String,
      scopeLevel: (j['scope_level'] as String?) ?? 'station',
      capabilities: ((j['capabilities'] as List?) ?? const []).cast<String>().toSet(),
      scopeGlobal: scope['global'] == true,
      stationIds: ((scope['station_ids'] as List?) ?? const []).cast<String>(),
      vendorId: scope['vendor_id'] as String?,
    );
  }

  Map<String, dynamic> toJson() => {
    'id': id,
    'name': name,
    'email': email,
    'role': role,
    'role_label': roleLabel,
    'scope_level': scopeLevel,
    'capabilities': capabilities.toList(),
    'scope': {'global': scopeGlobal, 'station_ids': stationIds, 'vendor_id': vendorId},
  };
}

/// `GET /stations` item.
class Station {
  const Station({
    required this.id,
    required this.code,
    required this.name,
    required this.timezone,
    required this.status,
    this.address = '',
    this.geoFence,
  });

  final String id;
  final String code;
  final String name;
  final String timezone;
  final String status;
  final String address;
  final Map<String, dynamic>? geoFence;

  factory Station.fromJson(Map<String, dynamic> j) => Station(
    id: j['id'] as String,
    code: j['code'] as String,
    name: j['name'] as String,
    timezone: (j['timezone'] as String?) ?? 'Asia/Kolkata',
    status: (j['status'] as String?) ?? 'active',
    address: (j['address'] as String?) ?? '',
    geoFence: (j['geo_fence'] as Map?)?.cast<String, dynamic>(),
  );

  Map<String, dynamic> toJson() => {
    'id': id,
    'code': code,
    'name': name,
    'timezone': timezone,
    'status': status,
    'address': address,
    'geo_fence': geoFence,
  };
}

sealed class AuthState {
  const AuthState();
}

/// Restoring a saved session at startup.
class AuthLoading extends AuthState {
  const AuthLoading();
}

class SignedOut extends AuthState {
  const SignedOut({this.message});

  /// Why the user was signed out (e.g. session expired), shown on the login screen.
  final String? message;
}

/// Mobile: a dashboard/staff user with a JWT.
class UserSession extends AuthState {
  const UserSession(this.user);
  final AuthUser user;
}

/// Kiosk: a registered device. Its scope is exactly one station.
class DeviceSession extends AuthState {
  const DeviceSession(this.station);
  final Station station;
}
