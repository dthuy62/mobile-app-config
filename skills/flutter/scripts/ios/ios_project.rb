# Edits a Flutter app's ios/Runner.xcodeproj. Usage: ruby ios_project.rb <command> <payload.json>
# Prints one JSON object {"changed": bool, "errors": [str], "data": {}}.
require "json"
require "xcodeproj"

BASES = %w[Debug Profile Release].freeze
RUNNER = "Runner".freeze
RUNNER_TESTS = "RunnerTests".freeze
BUNDLE_ID = "PRODUCT_BUNDLE_IDENTIFIER".freeze
XCCONFIG_OWNED = ["#include", "PRODUCT_BUNDLE_IDENTIFIER =", "APP_DISPLAY_NAME ="].freeze
COPY_PHASE = "Copy GoogleService-Info.plist".freeze
COPY_SCRIPT = <<~'SH'.freeze
  case "$CONFIGURATION" in *-*) ;; *) echo "error: build with --flavor <name>"; exit 1 ;; esac
  FLAVOR="${CONFIGURATION##*-}"
  SRC="${SRCROOT}/flavors/${FLAVOR}/GoogleService-Info.plist"
  # Like Android's missingGoogleServicesStrategy WARN: a flavor without a Firebase project builds without Firebase.
  [ -f "$SRC" ] || { echo "warning: no $SRC; ${FLAVOR} builds without Firebase"; exit 0; }
  cp -f "$SRC" "${BUILT_PRODUCTS_DIR}/${PRODUCT_NAME}.app/GoogleService-Info.plist"
SH
CRASHLYTICS_PHASE = "Upload Crashlytics symbols".freeze
# The scheme pre-action `flutter build` adds (swift_package_manager_integration_migration.dart); without it the
# flavor schemes flip in git on every build, and an Xcode build may use a stale engine.
PREPARE_TITLE = "Run Prepare Flutter Framework Script".freeze
# Escaped as Flutter writes it, so the scheme matches byte for byte (REXML would escape a raw value again).
PREPARE_SCRIPT_XML = "/bin/sh &quot;$FLUTTER_ROOT/packages/flutter_tools/bin/xcode_backend.sh&quot; prepare&#10;".freeze
SCHEME_ACTIONS = %w[BuildAction TestAction LaunchAction ProfileAction AnalyzeAction ArchiveAction].freeze
# Phases flutterfire adds that need flutterfire on every build machine; the copy phase and CRASHLYTICS_PHASE replace them.
FLUTTERFIRE_BUILD_CALL = /flutterfire\s+(upload-crashlytics-symbols|bundle-service-file)\b/.freeze
# Calls Crashlytics' own run script (CocoaPods, else the SPM checkout in DerivedData) with the plist the copy phase put in the app.
CRASHLYTICS_SCRIPT = <<~'SH'.freeze
  case "$CONFIGURATION" in Debug*) exit 0 ;; esac
  if [ -n "$PODS_ROOT" ] && [ -x "$PODS_ROOT/FirebaseCrashlytics/run" ]; then
    RUN="$PODS_ROOT/FirebaseCrashlytics/run"
  else
    DERIVED_DATA_PATH=$(echo "$BUILD_ROOT" | sed -E 's|(.*DerivedData/[^/]+).*|\1|')
    RUN="${DERIVED_DATA_PATH}/SourcePackages/checkouts/firebase-ios-sdk/Crashlytics/run"
  fi
  [ -x "$RUN" ] || { echo "warning: Crashlytics run script not found; dSYM not uploaded"; exit 0; }
  PLIST="${BUILT_PRODUCTS_DIR}/${PRODUCT_NAME}.app/GoogleService-Info.plist"
  [ -f "$PLIST" ] || { echo "warning: no GoogleService-Info.plist in the app; dSYM not uploaded"; exit 0; }
  "$RUN" -gsp "$PLIST" -p ios
SH

# Same inputs flutterfire sets (firebase_apple_writes.dart): they make Xcode run the phase after dsymutil.
CRASHLYTICS_INPUTS = [
  "${DWARF_DSYM_FOLDER_PATH}/${DWARF_DSYM_FILE_NAME}",
  "${DWARF_DSYM_FOLDER_PATH}/${DWARF_DSYM_FILE_NAME}/Contents/Info.plist",
  "${DWARF_DSYM_FOLDER_PATH}/${DWARF_DSYM_FILE_NAME}/Contents/Resources/DWARF/${EXECUTABLE_NAME}",
  "$(TARGET_BUILD_DIR)/$(EXECUTABLE_PATH)",
].freeze

# Each check calls issue(message) { fix }: in fix mode the block runs and the project counts as changed,
# in validate mode the message becomes an error. One code path keeps flavors and validate-flavors in step.
class Run
  attr_reader :issues, :fix

  def initialize(fix)
    @fix = fix
    @issues = []
  end

  def issue(message)
    @issues << message
    yield if @fix
  end
end

def runner_target(project)
  project.native_targets.find { |t| t.name == RUNNER } or raise "No #{RUNNER} target in #{project.path}"
end

def info(payload)
  project = Xcodeproj::Project.open(payload["project"])
  release = runner_target(project).build_configurations.find { |c| c.name == "Release" }
  bundle_id = release && release.build_settings["PRODUCT_BUNDLE_IDENTIFIER"]
  { "changed" => false, "errors" => [], "data" => {
    "bundleId" => bundle_id, "configurations" => project.build_configurations.map(&:name)
  } }
end

def add_config(project, list, base_name, name)
  base = list.build_configurations.find { |c| c.name == base_name } or raise "#{base_name} config missing"
  config = project.new(Xcodeproj::Project::Object::XCBuildConfiguration)
  config.name = name
  config.build_settings = Marshal.load(Marshal.dump(base.build_settings))
  config.base_configuration_reference = base.base_configuration_reference
  list.build_configurations << config
  config
end

def xcconfig_ref(project, path)
  project.files.find { |f| f.path == path } ||
    (project.main_group["Flutter"] || project.main_group).new_reference(path)
end

def write_file(run, path, content, label)
  return if File.exist?(path) && File.read(path) == content

  run.issue("#{label} is missing or out of date") { File.write(path, content) }
end

def configure_flavors(run, payload)
  project = Xcodeproj::Project.open(payload["project"])
  ios_dir = File.dirname(payload["project"])
  runner = runner_target(project)
  before = run.issues.size
  payload["flavors"].each_key do |flavor|
    BASES.each do |base|
      name = "#{base}-#{flavor}"
      [[project, project.build_configuration_list, "project"]].concat(
        project.native_targets.map { |t| [t, t.build_configuration_list, "target #{t.name}"] }
      ).each do |_, list, label|
        next if list.build_configurations.any? { |c| c.name == name }

        run.issue("Build configuration #{name} missing on #{label}") { add_config(project, list, base, name) }
      end
      config = runner.build_configurations.find { |c| c.name == name }
      rel = "Flutter/#{name}.xcconfig"
      if config && config.base_configuration_reference&.path != rel
        run.issue("#{RUNNER} #{name} does not use #{rel}") do
          config.base_configuration_reference = xcconfig_ref(project, rel)
        end
      end
      if config&.build_settings&.key?("PRODUCT_BUNDLE_IDENTIFIER")
        run.issue("#{RUNNER} #{name} sets PRODUCT_BUNDLE_IDENTIFIER; the xcconfig must decide it") do
          config.build_settings.delete("PRODUCT_BUNDLE_IDENTIFIER")
        end
      end
    end
  end
  configure_base_bundle_ids(run, project, payload["baseBundleId"]) if payload["baseBundleId"]
  # Saving re-serializes project.pbxproj, so only save when the project itself changed.
  project.save if run.fix && run.issues.size > before
  configure_xcconfigs(run, payload, ios_dir)
  configure_base_xcconfigs(run, payload, ios_dir)
  configure_info_plist(run, ios_dir)
  configure_schemes(run, payload, runner)
end

# Plain Debug/Profile/Release builds use the base id; RunnerTests configs that set one use <base>.RunnerTests.
def configure_base_bundle_ids(run, project, base)
  wanted = runner_target(project).build_configurations.select { |c| BASES.include?(c.name) }.map { |c| [c, RUNNER, base] }
  tests = project.native_targets.find { |t| t.name == RUNNER_TESTS }
  tests&.build_configurations&.each do |c|
    wanted << [c, RUNNER_TESTS, "#{base}.#{RUNNER_TESTS}"] if c.build_settings.key?(BUNDLE_ID)
  end
  wanted.each do |config, target, id|
    next if config.build_settings[BUNDLE_ID] == id

    run.issue("#{target} #{config.name} #{BUNDLE_ID} is not #{id}") { config.build_settings[BUNDLE_ID] = id }
  end
end

# Plain Debug/Release builds (no --flavor) keep a display name.
def configure_base_xcconfigs(run, payload, ios_dir)
  %w[Debug Release].each do |base|
    rel = "Flutter/#{base}.xcconfig"
    path = File.join(ios_dir, rel)
    write_file(run, path, set_xcconfig_keys(File.read(path), "APP_DISPLAY_NAME" => payload["appName"]),
               "ios/#{rel} APP_DISPLAY_NAME")
  end
end

def configure_xcconfigs(run, payload, ios_dir)
  payload["flavors"].each do |flavor, values|
    BASES.each do |base|
      rel = "Flutter/#{base}-#{flavor}.xcconfig"
      path = File.join(ios_dir, rel)
      # Keep lines this step does not own, such as the Google Sign-In keys `firebase` writes.
      kept = File.exist?(path) ? File.readlines(path).reject { |l| l.start_with?(*XCCONFIG_OWNED) } : []
      write_file(run, path, <<~XCCONFIG + kept.join, "ios/#{rel}")
        #include? "Pods/Target Support Files/Pods-Runner/Pods-Runner.#{base.downcase}-#{flavor}.xcconfig"
        #include "Generated.xcconfig"
        PRODUCT_BUNDLE_IDENTIFIER = #{values["bundleId"]}
        APP_DISPLAY_NAME = #{values["appName"]}
      XCCONFIG
    end
  end
end

def configure_info_plist(run, ios_dir)
  path = File.join(ios_dir, "Runner", "Info.plist")
  text = File.read(path)
  entry = "<key>CFBundleDisplayName</key>\n\t<string>$(APP_DISPLAY_NAME)</string>"
  pattern = %r{<key>CFBundleDisplayName</key>\s*<string>[^<]*</string>}
  return if text.include?(entry)

  updated = text.match?(pattern) ? text.sub(pattern) { entry } : text.sub("<dict>\n", "<dict>\n\t#{entry}\n")
  run.issue("ios/Runner/Info.plist CFBundleDisplayName is not $(APP_DISPLAY_NAME)") { File.write(path, updated) }
end

def configure_schemes(run, payload, runner)
  dir = File.join(payload["project"], "xcshareddata", "xcschemes")
  template = File.join(dir, "#{RUNNER}.xcscheme")
  payload["flavors"].each_key do |flavor|
    path = File.join(dir, "#{flavor}.xcscheme")
    scheme = Xcodeproj::XCScheme.new(template)
    scheme.launch_action.build_configuration = "Debug-#{flavor}"
    scheme.test_action.build_configuration = "Debug-#{flavor}"
    scheme.analyze_action.build_configuration = "Debug-#{flavor}"
    scheme.profile_action.build_configuration = "Profile-#{flavor}"
    scheme.archive_action.build_configuration = "Release-#{flavor}"
    keep_scheme_actions(scheme, Xcodeproj::XCScheme.new(path)) if File.exist?(path)
    ensure_prepare_action(scheme, runner)
    write_file(run, path, scheme.to_s, "ios/Runner.xcodeproj/xcshareddata/xcschemes/#{flavor}.xcscheme")
  end
end

def prepend_element(parent, element)
  first = parent.elements[1]
  first ? parent.insert_before(first, element) : parent.add_element(element)
  element
end

# An existing flavor scheme keeps its own pre- and post-actions, not the Runner scheme's.
def keep_scheme_actions(scheme, existing)
  SCHEME_ACTIONS.each do |name|
    action = scheme.doc.root.elements[name] or next
    %w[PostActions PreActions].each do |kind| # prepended in reverse, so PreActions ends up first
      action.delete_element(kind)
      source = existing.doc.root.elements["#{name}/#{kind}"]
      prepend_element(action, source.remove) if source # moved, not cloned: a clone re-escapes &#10;
    end
  end
end

def ensure_prepare_action(scheme, runner)
  build = scheme.doc.root.elements["BuildAction"] or raise "#{RUNNER}.xcscheme has no BuildAction"
  pre = build.elements["PreActions"] || prepend_element(build, REXML::Element.new("PreActions"))
  return if pre.get_elements("ExecutionAction/ActionContent").any? { |c| c.attributes["title"] == PREPARE_TITLE }

  node = REXML::Document.new(%(<ActionContent title="#{PREPARE_TITLE}" scriptText="#{PREPARE_SCRIPT_XML}"/>)).root
  content = Xcodeproj::XCScheme::ShellScriptActionContent.new(node)
  content.buildable_reference = Xcodeproj::XCScheme::BuildableReference.new(runner)
  action = Xcodeproj::XCScheme::ExecutionAction.new(nil, :shell_script)
  action.action_content = content
  prepend_element(pre, action.xml_element)
end

def flavors(payload)
  run = Run.new(true)
  configure_flavors(run, payload)
  { "changed" => run.issues.any?, "errors" => [], "data" => {} }
end

def validate_flavors(payload)
  run = Run.new(false)
  configure_flavors(run, payload) # flavors may share one bundle id: the ids come from the config
  { "changed" => false, "errors" => run.issues, "data" => {} }
end

def configure_firebase(run, payload)
  project = Xcodeproj::Project.open(payload["project"])
  runner = runner_target(project)
  before = run.issues.size
  configure_copy_phase(run, runner)
  configure_crashlytics(run, runner)
  project.save if run.fix && run.issues.size > before
  return unless payload["googleSignIn"]

  ios_dir = File.dirname(payload["project"])
  configure_sign_in_xcconfigs(run, payload, ios_dir)
  configure_sign_in_plist(run, ios_dir)
end

def configure_copy_phase(run, runner)
  phases = runner.build_phases
  resources = runner.resources_build_phase
  place = lambda do |phase|
    phases.delete(phase)
    phases.insert(phases.index(resources) + 1, phase)
  end
  phase = runner.shell_script_build_phases.find { |p| p.name == COPY_PHASE }
  if phase.nil?
    run.issue("#{RUNNER} has no #{COPY_PHASE} build phase") do
      phase = runner.new_shell_script_build_phase(COPY_PHASE)
      phase.shell_script = COPY_SCRIPT
      phase.always_out_of_date = "1"
      place.call(phase)
    end
    return
  end
  run.issue("#{RUNNER} #{COPY_PHASE} script is out of date") { phase.shell_script = COPY_SCRIPT } if phase.shell_script != COPY_SCRIPT
  if phase.always_out_of_date != "1"
    run.issue("#{RUNNER} #{COPY_PHASE} must run on every build (always_out_of_date)") { phase.always_out_of_date = "1" }
  end
  return if phases.index(phase) > phases.index(resources)

  run.issue("#{RUNNER} #{COPY_PHASE} must run after Copy Bundle Resources") { place.call(phase) }
end

def configure_crashlytics(run, runner)
  runner.shell_script_build_phases.select { |p| p.shell_script.to_s.match?(FLUTTERFIRE_BUILD_CALL) }.each do |p|
    run.issue("#{RUNNER} build phase #{p.name} calls flutterfire at build time") { p.remove_from_project }
  end
  phase = runner.shell_script_build_phases.find { |p| p.name == CRASHLYTICS_PHASE }
  if phase.nil?
    run.issue("#{RUNNER} has no #{CRASHLYTICS_PHASE} build phase") do
      phase = runner.new_shell_script_build_phase(CRASHLYTICS_PHASE)
      phase.shell_script = CRASHLYTICS_SCRIPT
      phase.input_paths = CRASHLYTICS_INPUTS
    end
    return
  end
  if phase.shell_script != CRASHLYTICS_SCRIPT || phase.input_paths != CRASHLYTICS_INPUTS
    run.issue("#{RUNNER} #{CRASHLYTICS_PHASE} script is out of date") do
      phase.shell_script = CRASHLYTICS_SCRIPT
      phase.input_paths = CRASHLYTICS_INPUTS
    end
  end
  return if runner.build_phases.last.equal?(phase)

  run.issue("#{RUNNER} #{CRASHLYTICS_PHASE} must be the last build phase") do
    runner.build_phases.delete(phase)
    runner.build_phases << phase
  end
end

def set_xcconfig_keys(text, values)
  values.reduce(text) do |out, (key, value)|
    line = "#{key} = #{value}\n"
    pattern = /^#{Regexp.escape(key)}\s*=.*\n?/
    next out.sub(pattern) { line } if out.match?(pattern)

    out.empty? || out.end_with?("\n") ? out + line : "#{out}\n#{line}"
  end
end

def configure_sign_in_xcconfigs(run, payload, ios_dir)
  payload["flavors"].each do |flavor|
    ids = payload["clientIds"].fetch(flavor) { raise "clientIds has no entry for flavor #{flavor}" }
    BASES.each do |base|
      rel = "Flutter/#{base}-#{flavor}.xcconfig"
      path = File.join(ios_dir, rel)
      write_file(run, path, set_xcconfig_keys(File.read(path), ids.slice("GID_CLIENT_ID", "REVERSED_CLIENT_ID")),
                 "ios/#{rel} Google Sign-In keys")
    end
  end
end

def configure_sign_in_plist(run, ios_dir)
  path = File.join(ios_dir, "Runner", "Info.plist")
  text = File.read(path)
  updated = text
  gid = "<key>GIDClientID</key>\n\t<string>$(GID_CLIENT_ID)</string>"
  gid_pattern = %r{<key>GIDClientID</key>\s*<string>[^<]*</string>}
  unless updated.include?(gid)
    updated = updated.match?(gid_pattern) ? updated.sub(gid_pattern) { gid } : updated.sub("<dict>\n", "<dict>\n\t#{gid}\n")
  end
  scheme = "<string>$(REVERSED_CLIENT_ID)</string>"
  unless updated.include?(scheme)
    url_type = "<dict>\n\t\t\t<key>CFBundleURLSchemes</key>\n\t\t\t<array>\n\t\t\t\t#{scheme}\n\t\t\t</array>\n\t\t</dict>"
    types = %r{<key>CFBundleURLTypes</key>\s*<array>\n?}
    updated = if updated.match?(types)
                updated.sub(types) { |m| "#{m.chomp}\n\t\t#{url_type}\n" }
              else
                updated.sub("<dict>\n", "<dict>\n\t<key>CFBundleURLTypes</key>\n\t<array>\n\t\t#{url_type}\n\t</array>\n")
              end
  end
  return if updated == text

  run.issue("ios/Runner/Info.plist lacks GIDClientID = $(GID_CLIENT_ID) or URL scheme $(REVERSED_CLIENT_ID)") do
    File.write(path, updated)
  end
end

def firebase(payload)
  run = Run.new(true)
  configure_firebase(run, payload)
  { "changed" => run.issues.any?, "errors" => [], "data" => {} }
end

def validate_firebase(payload)
  run = Run.new(false)
  configure_firebase(run, payload)
  { "changed" => false, "errors" => run.issues, "data" => {} }
end

APPICON = "ASSETCATALOG_COMPILER_APPICON_NAME".freeze

# Each listed flavor's xcconfigs pick AppIcon-<flavor>; a target-level setting would override them.
def configure_icons(run, payload)
  project = Xcodeproj::Project.open(payload["project"])
  ios_dir = File.dirname(payload["project"])
  before = run.issues.size
  runner_target(project).build_configurations.each do |config|
    next unless payload["flavors"].include?(config.name.split("-", 2)[1]) && config.build_settings.key?(APPICON)

    run.issue("#{RUNNER} #{config.name} sets #{APPICON}; the xcconfig must decide it") do
      config.build_settings.delete(APPICON)
    end
  end
  project.save if run.fix && run.issues.size > before
  payload["flavors"].product(BASES).each do |flavor, base|
    rel = "Flutter/#{base}-#{flavor}.xcconfig"
    path = File.join(ios_dir, rel)
    write_file(run, path, set_xcconfig_keys(File.read(path), APPICON => "AppIcon-#{flavor}"), "ios/#{rel} #{APPICON}")
  end
end

def icons(payload)
  run = Run.new(true)
  configure_icons(run, payload)
  { "changed" => run.issues.any?, "errors" => [], "data" => {} }
end

def validate_icons(payload)
  run = Run.new(false)
  configure_icons(run, payload)
  { "changed" => false, "errors" => run.issues, "data" => {} }
end

COMMANDS = {
  "info" => :info, "flavors" => :flavors, "validate-flavors" => :validate_flavors,
  "firebase" => :firebase, "validate-firebase" => :validate_firebase,
  "icons" => :icons, "validate-icons" => :validate_icons
}.freeze

command, payload_path = ARGV
abort "Usage: ruby #{File.basename(__FILE__)} <#{COMMANDS.keys.join("|")}> <payload.json>" unless COMMANDS.key?(command) && payload_path
puts JSON.generate(send(COMMANDS[command], JSON.parse(File.read(payload_path))))
