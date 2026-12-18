from django.core.management.base import BaseCommand
from apps.accounts.models import Permissions


class Command(BaseCommand):
    help = 'Seeds Permission Master with hierarchical structure'

    def handle(self, *args, **kwargs):
        self.stdout.write(self.style.WARNING('Starting permission seed...'))
        
        permissions_data = [
            # (code, name, description, module, permission_type, display_order)

            # Dashboards
            ('ACCESS_DASHBOARD', 'Access Dashboard', 'Can access dashboards',
            'DASHBOARD', 'MODULE_ACCESS', 0),

            ('INJURY_DASHBOARD', 'Access Injury Dashboard',
            'Can access Injury dashboard',
            'DASHBOARD', 'VIEW', 1),

            ('HAZARD_DASHBOARD', 'Access Hazard Dashboard',
            'Can access Hazard dashboard',
            'DASHBOARD', 'VIEW', 2),

            ('INSPECTION_DASHBOARD', 'Access Inspection Dashboard',
            'Can access Inspection dashboard',
            'DASHBOARD', 'VIEW', 3),
            # === USER MANAGEMENT ===
            ('CAN_CREATE_USERS', 'Can Create Users', 'Can create users for their assigned plants only',
            None, 'MANAGE', 0),
            # === Organization Setup ===
            ('CAN_ACCESS_ORGANIZATION', 'Access Organization Setup', 'Can Access Organization Setup',None,'MANAGE',0),
            # === INJURY MODULE ===
            ('ACCESS_INJURY_MODULE', 'Access Injury Module', 'Can access injury module', 
             'INJURY', 'MODULE_ACCESS', 0),
            ('CREATE_INJURY', 'Create Injury', 'Can create injuries', 
             'INJURY', 'CREATE', 1),
            ('EDIT_INJURY', 'Edit Injury', 'Can edit injuries', 
             'INJURY', 'EDIT', 2),
            ('VIEW_INJURY', 'View Injury', 'Can view injuries', 
             'INJURY', 'VIEW', 3),
            # ('DELETE_INJURY', 'Delete Injury', 'Can delete injuries', 
            #  'INJURY', 'DELETE', 4),
            ('INVESTIGATE_INJURY', 'Investigate Injury', 'Can investigate injuries', 
             'INJURY', 'MANAGE', 4),
            ('ADD_INJURY_ACTION', 'Add Injury Action', 'Can add action items', 
             'INJURY', 'MANAGE', 5),
            ('APPROVE_INJURY', 'Approve Injury', 'Can approve injuries', 
             'INJURY', 'APPROVE', 6),
            ('CLOSE_INJURY', 'Close Injury', 'Can close injuries', 
             'INJURY', 'CLOSE', 7),
            ('EXPORT_INJURY_PDF','Export Injury PDF','Can export injuries pdf',
            'INJURY','EXPORT',8),
            
            # === HAZARD MODULE ===
            ('ACCESS_HAZARD_MODULE', 'Access Hazard Module', 'Can access hazard module', 
             'HAZARD', 'MODULE_ACCESS', 0),
            ('CREATE_HAZARD', 'Create Hazard', 'Can create hazards', 
             'HAZARD', 'CREATE', 1),
            ('EDIT_HAZARD', 'Edit Hazard', 'Can edit hazards', 
             'HAZARD', 'EDIT', 2),
            ('VIEW_HAZARD', 'View Hazard', 'Can view hazards', 
             'HAZARD', 'VIEW', 3),
            # ('DELETE_HAZARD', 'Delete Hazard', 'Can delete hazards', 
            #  'HAZARD', 'DELETE', 4),
            ('ADD_HAZARD_ACTION', 'Add Hazard Action', 'Can add action items', 
             'HAZARD', 'MANAGE', 4),
            ('EDIT_HAZARD_ACTION', 'Edit Hazard Action', 'Can edit action items', 
             'HAZARD', 'MANAGE', 5),
            ('EXPORT_HAZARD_PDF','Export Hazard PDF','Can export hazards pdf',
            'HAZARD','EXPORT',6),
            # ('DELETE_HAZARD_ACTION', 'Delete Hazard Action', 'Can delete action items', 
            #  'HAZARD', 'MANAGE', 6),
            # ('APPROVE_HAZARD', 'Approve Hazard', 'Can approve hazards', 
            #  'HAZARD', 'APPROVE', 7),
            # ('CLOSE_HAZARD', 'Close Hazard', 'Can close hazards', 
            #  'HAZARD', 'CLOSE', 8),
            
            # === INSPECTION MODULE ===
            ('ACCESS_INSPECTION_MODULE', 'Access Inspection Module', 'Can access inspection module', 
             'INSPECTION', 'MODULE_ACCESS', 0),
            ('CREATE_INSPECTION', 'Create Inspection', 'Can create inspections', 
             'INSPECTION', 'CREATE', 1),
            ('CONDUCT_INSPECTION', 'Conduct Inspection', 'Can conduct inspections', 
             'INSPECTION', 'MANAGE', 2),
            ('VIEW_INSPECTION', 'View Inspection', 'Can view inspections', 
             'INSPECTION', 'VIEW', 3),
            ('EXPORT_INSPECTION_PDF', 'Export Inspection PDF', 'Can export inspection pdfs',
             'INSPECTION', 'EXPORT', 4),
            # ('APPROVE_INSPECTION', 'Approve Inspection', 'Can approve inspections', 
            #  'INSPECTION', 'APPROVE', 4),
            ('VIEW_NO_ANSWER_ITEMS', 'View No Answer Items', 'Can view no answer assigned items',
            'INSPECTION', 'VIEW', 5),
            ('MANAGE_INSPECTION_CONFIGURATION', 'Manage Inspection Configuration', 'Can manage inspection configuration',
            'INSPECTION', 'MANAGE', 6),
            # === REPORTS MODULE ===
            # ('ACCESS_REPORTS_MODULE', 'Access Reports Module', 'Can access reports module', 
            #  'REPORTS', 'MODULE_ACCESS', 0),
            # ('GENERATE_REPORTS', 'Generate Reports', 'Can generate reports', 
            #  'REPORTS', 'MANAGE', 1),
            # ('VIEW_REPORTS', 'View Reports', 'Can view reports', 
            #  'REPORTS', 'VIEW', 2),
            # ('EXPORT_REPORTS', 'Export Reports', 'Can export reports', 
            #  'REPORTS', 'EXPORT', 3),
            
            # === ENV DATA MODULE ===
            ('ACCESS_ENV_DATA_MODULE', 'Access Env Data Module', 'Can access environmental data module', 
             'ENV_DATA', 'MODULE_ACCESS', 0),
            ('CREATE_ENV_DATA', 'Enter Env Data', 'Can enter environmental data', 
             'ENV_DATA', 'CREATE', 1),
            # ('EDIT_ENV_DATA', 'Edit Env Data', 'Can edit environmental data', 
            #  'ENV_DATA', 'EDIT', 2),
            ('VIEW_ENV_DATA', 'View Env Data', 'Can view environmental data', 
             'ENV_DATA', 'VIEW', 2),
            # ('DELETE_ENV_DATA', 'Delete Env Data', 'Can delete environmental data', 
            #  'ENV_DATA', 'DELETE', 4),
            # ('MANAGE_ENV_QUESTIONS', 'Manage Env Questions', 'Can manage questions', 
            #  'ENV_DATA', 'MANAGE', 4),
            # ('MANAGE_ENV_UNITS', 'Manage Units', 'Can manage units', 
            #  'ENV_DATA', 'MANAGE', 5),
            ('EXPORT_ENV_DATA', 'Export Env Data', 'Can export data', 
             'ENV_DATA', 'EXPORT', 3),

            # === EMERGENCY MODULE ===
            ('ACCESS_EMERGENCY_MODULE', 'Access Emergency Module', 'Can access emergency module',
             'EMERGENCY', 'MODULE_ACCESS', 0),
            ('ACCESS_EMERGENCY_DRILL_MODULE', 'Access Emergency Drill Module', 'Can access emergency drill module',
             'EMERGENCY', 'MODULE_ACCESS', 1),
            ('SCHEDULE_EMERGENCY_DRILL', 'Schedule Emergency Drill', 'Can schedule emergency drills',
             'EMERGENCY', 'MANAGE', 2),
            ('VIEW_EMERGENCY_DRILL', 'View Emergency Drill', 'Can view emergency drill details',
             'EMERGENCY', 'VIEW', 3),
            ('CREATE_EMERGENCY_REPORT', 'Create Emergency Report', 'Can create emergency reports',
             'EMERGENCY', 'CREATE', 4),
            ('VIEW_EMERGENCY_REPORT', 'View Emergency Report', 'Can view emergency reports',
             'EMERGENCY', 'VIEW', 5),
            ('EDIT_EMERGENCY_REPORT', 'Edit Emergency Report', 'Can edit emergency reports',
             'EMERGENCY', 'EDIT', 6),
            ('DOWNLOAD_EMERGENCY_REPORT', 'Download Emergency Report', 'Can download emergency reports',
             'EMERGENCY', 'EXPORT', 7),
            ('CREATE_INVESTIGATION_EMERGENCY', 'Create Investigation', 'Can create investigations for emergency reports',
             'EMERGENCY', 'CREATE', 8),
            ('CREATE_CAPA', 'Create CAPA', 'Can create CAPAs',
             'EMERGENCY', 'CREATE', 9),
            ('CLOSE_EMERGENCY', 'Close Emergency', 'Can close emergency reports',
             'EMERGENCY', 'CLOSE', 10),

            # === CAPA MODULE ===
            ('ACCESS_CAPA_MODULE', 'Access CAPA Module', 'Can access CAPA module',
             'CAPA', 'MODULE_ACCESS', 0),
            ('CAPA_VIEW', 'View CAPA', 'Can view CAPA records',
             'CAPA', 'VIEW', 1),
            ('CAPA_CREATE', 'Create CAPA', 'Can create CAPA records',
             'CAPA', 'CREATE', 2),
            ('CAPA_EDIT', 'Edit CAPA', 'Can edit CAPA records',
             'CAPA', 'EDIT', 3),
            ('CAPA_ASSIGN', 'Assign CAPA', 'Can assign CAPA owners and actions',
             'CAPA', 'MANAGE', 4),
            ('CAPA_INVESTIGATE', 'Investigate CAPA', 'Can perform CAPA investigation',
             'CAPA', 'MANAGE', 5),
            ('CAPA_RCA', 'CAPA RCA', 'Can perform CAPA root cause analysis',
             'CAPA', 'MANAGE', 6),
            ('CAPA_APPROVE_INVESTIGATION', 'Approve CAPA Investigation', 'Can approve CAPA investigation',
             'CAPA', 'APPROVE', 7),
            ('CAPA_MANAGE_ACTIONS', 'Manage CAPA Actions', 'Can manage CAPA actions',
             'CAPA', 'MANAGE', 8),
            ('CAPA_COMPLETE_ACTION', 'Complete CAPA Action', 'Can complete CAPA actions',
             'CAPA', 'MANAGE', 9),
            ('CAPA_VERIFY_ACTION', 'Verify CAPA Action', 'Can verify CAPA actions',
             'CAPA', 'APPROVE', 10),
            ('CAPA_EFFECTIVENESS', 'CAPA Effectiveness Review', 'Can perform CAPA effectiveness review',
             'CAPA', 'MANAGE', 11),
            ('CAPA_CLOSE', 'Close CAPA', 'Can close CAPA records',
             'CAPA', 'CLOSE', 12),
            ('CAPA_REOPEN', 'Reopen CAPA', 'Can reopen CAPA records',
             'CAPA', 'MANAGE', 13),
            ('CAPA_EXPORT', 'Export CAPA', 'Can export CAPA reports',
             'CAPA', 'EXPORT', 14),

            # === TRAINING MODULE ===
            ('ACCESS_TRAINING_MODULE', 'Access Training Module', 'Can access training module',
            'TRAINING', 'MODULE_ACCESS', 0),

            ('CREATE_TRAINING_SESSION', 'Create Training Session', 'Can create training sessions',
            'TRAINING', 'CREATE', 1),

            ('EDIT_TRAINING_SESSION', 'Edit Training Session', 'Can edit training sessions',
            'TRAINING', 'EDIT', 2),

            ('VIEW_TRAINING_SESSION', 'View Training Session', 'Can view training sessions',
            'TRAINING', 'VIEW', 3),

            ('MARK_TRAINING_ATTENDANCE', 'Mark Training Attendance', 'Can mark attendance for sessions',
            'TRAINING', 'MANAGE', 4),

            ('UPLOAD_TRAINING_CERTIFICATE', 'Upload Training Certificate', 'Can upload certificates manually',
            'TRAINING', 'MANAGE', 5),

            ('VIEW_TRAINING_COMPLIANCE', 'View Training Compliance', 'Can view compliance matrix/reports',
            'TRAINING', 'VIEW', 6),

            ('MANAGE_TRAINING_TOPICS', 'Manage Training Topics', 'Can create/edit training topics master',
            'TRAINING', 'MANAGE', 7),

            ('MANAGE_TRAINING_REQUIREMENTS', 'Manage Training Requirements', 'Can define who needs what training',
            'TRAINING', 'MANAGE', 8),

            ('CLOSE_TRAINING_SESSION', 'Close Training Session', 'Can mark session as completed',
            'TRAINING', 'CLOSE', 9),

            # === PERMIT DATA MODULE ===
            ('ACCESS_PERMIT_MODULE', 'Access Permit Module', 'Can access permit module', 
             'PERMIT', 'MODULE_ACCESS', 0),
            ('CREATE_PERMIT', 'Create Permit', 'Can create permit', 
             'PERMIT', 'CREATE', 1),
            ('VIEW_PERMIT', 'View Permit', 'Can view permit', 
             'PERMIT', 'VIEW', 2),
            ('APPROVE_PERMIT', 'Approve Permit', 'Can approve permit', 
             'PERMIT', 'APPROVE', 3),
            ('MANAGE_PERMIT_CONFIGURATION', 'Manage Permit Configuration', 'Can manage permit configuration',
            'PERMIT', 'MANAGE', 4),

            # === CHEMICAL DATA MODULE ===
            ('ACCESS_CHEMICAL_MODULE', 'Access Chemical Module', 'Can access chemical module', 
             'CHEMICAL', 'MODULE_ACCESS', 0),
            ('ADD_CHEMICAL', 'Add Chemical', 'Can add chemical', 
             'CHEMICAL', 'CREATE', 1),
            ('REQUEST_CHEMICAL', 'Request Chemical', 'Can request chemical', 
             'CHEMICAL', 'CREATE', 2),
            ('VIEW_CHEMICAL', 'View Chemical', 'Can view chemical', 
             'CHEMICAL', 'VIEW', 3),
            ('APPROVE_CHEMICAL', 'Approve Chemical', 'Can approve chemical', 
             'CHEMICAL', 'APPROVE', 4),

            # === AUDIT DATA MODULE ===
            ('ACCESS_AUDIT_MODULE', 'Access Audit Module', 'Can access audit module', 
             'AUDIT', 'MODULE_ACCESS', 0),
            ('CREATE_AUDIT', 'Create Audit', 'Can create audit', 
             'AUDIT', 'CREATE', 1),
            ('CONDUCT_AUDIT', 'Conduct Audit', 'Can conduct audit', 
             'AUDIT', 'CREATE', 2),
            ('VIEW_AUDIT', 'View Audit', 'Can view audit', 
             'AUDIT', 'VIEW', 3),
             ('VIEW_OPEN_FINDINGS', 'View Open Findings', 'Can view open findings',
            'AUDIT', 'VIEW', 4),
            ('APPROVE_FINDING', 'Approve Finding', 'Can approve finding', 
             'AUDIT', 'APPROVE', 5),
            ('CREATE_CAPA', 'Create CAPA', 'Can create CAPA', 
             'AUDIT', 'CREATE', 6),
            ('MANAGE_AUDIT_CONFIGURATION', 'Manage Audit Configuration', 'Can manage audit configuration',
            'AUDIT', 'MANAGE', 7),

            # === LEGAL COMPLIANCE MODULE ===

            ('ACCESS_LEGAL_COMPLIANCE_MODULE', 'Access Legal Compliance Module', 'Can access legal compliance module',
            'LEGAL_COMPLIANCE', 'MODULE_ACCESS', 0),

            ('MANAGE_LEGAL_COMPLIANCE_CONFIGURATION', 'Manage Legal Compliance Configuration', 'Can manage legal compliance configuration',
            'LEGAL_COMPLIANCE', 'MANAGE', 1),

            ('VIEW_LEGAL_COMPLIANCE_DASHBOARD', 'View Legal Compliance Dashboard', 'Can view legal compliance dashboard',
            'LEGAL_COMPLIANCE', 'VIEW', 2),

            ('VIEW_LEGAL_COMPLIANCE_CALENDAR', 'View Legal Compliance Calendar', 'Can view legal compliance calendar',
            'LEGAL_COMPLIANCE', 'VIEW', 3),

            ('VIEW_LEGAL_FILINGS', 'View Legal Filings', 'Can view legal filings and returns',
            'LEGAL_COMPLIANCE', 'VIEW', 4),

            ('VIEW_LEGAL_NOTICES', 'View Legal Notices', 'Can view legal notices',
            'LEGAL_COMPLIANCE', 'VIEW', 5),

            ('VIEW_LEGAL_AUDITS', 'View Legal Audits', 'Can view legal audits',
            'LEGAL_COMPLIANCE', 'VIEW', 6),

            ('VIEW_LEGAL_REPORTS', 'View Legal Reports', 'Can view legal reports',
            'LEGAL_COMPLIANCE', 'VIEW', 7),

            ('CREATE_LEGAL_COMPLIANCE', 'Create Legal Compliance', 'Can create legal compliance requirements',
            'LEGAL_COMPLIANCE', 'CREATE', 8),

            ('EDIT_LEGAL_COMPLIANCE', 'Edit Legal Compliance', 'Can edit legal compliance requirements',
            'LEGAL_COMPLIANCE', 'EDIT', 9),

            ('VIEW_LEGAL_COMPLIANCE', 'View Legal Compliance', 'Can view legal compliance requirements',
            'LEGAL_COMPLIANCE', 'VIEW', 10),

            ('APPROVE_LEGAL_COMPLIANCE', 'Approve Legal Compliance', 'Can approve legal compliance submissions',
            'LEGAL_COMPLIANCE', 'APPROVE', 11),

            ('CLOSE_LEGAL_COMPLIANCE', 'Close Legal Compliance', 'Can close legal compliance items',
            'LEGAL_COMPLIANCE', 'CLOSE', 12),

            ('EXPORT_LEGAL_COMPLIANCE', 'Export Legal Compliance', 'Can export legal compliance reports',
            'LEGAL_COMPLIANCE', 'EXPORT', 13),

            # === BENCHMARKING MODULE ===
            ('ACCESS_BENCHMARKING', 'Access benchmarking', 'Can access benchmarking module',
            'BENCHMARKING', 'MODULE_ACCESS', 0),
            ('VIEW_BENCHMARKING', 'View benchmarking', 'Can view benchmarking data',
            'BENCHMARKING', 'VIEW', 1),
            ('MANAGE_BENCHMARK_FRAMEWORK', 'Manage benchmark frameworks', 'Can manage benchmark frameworks',
            'BENCHMARKING', 'MANAGE', 2),
            ('MANAGE_BENCHMARK_KPI', 'Manage benchmark KPIs', 'Can manage benchmark KPIs',
            'BENCHMARKING', 'MANAGE', 3),
            ('MANAGE_BENCHMARK_TARGET', 'Manage benchmark targets', 'Can manage benchmark targets',
            'BENCHMARKING', 'MANAGE', 4),
            ('MANAGE_PERFORMANCE_LEVEL', 'Manage performance levels', 'Can manage performance levels',
            'BENCHMARKING', 'MANAGE', 5),
            ('CALCULATE_BENCHMARK', 'Calculate benchmark', 'Can calculate benchmark results',
            'BENCHMARKING', 'MANAGE', 6),
            ('PUBLISH_BENCHMARK', 'Publish benchmark', 'Can publish benchmark results',
            'BENCHMARKING', 'APPROVE', 7),
            ('VIEW_ALL_BENCHMARK_SITES', 'View all benchmark sites', 'Can view benchmarks across all sites',
            'BENCHMARKING', 'VIEW', 8),
            ('VIEW_SITE_BENCHMARK', 'View site benchmark', 'Can view site-level benchmark',
            'BENCHMARKING', 'VIEW', 9),
            ('VIEW_DEPARTMENT_BENCHMARK', 'View department benchmark', 'Can view department-level benchmark',
            'BENCHMARKING', 'VIEW', 10),
            ('VIEW_GAP_ANALYSIS', 'View gap analysis', 'Can view benchmark gap analysis',
            'BENCHMARKING', 'VIEW', 11),
            ('EXPORT_BENCHMARK_REPORT', 'Export benchmark report', 'Can export benchmark reports',
            'BENCHMARKING', 'EXPORT', 12),


            # ==========================================================
            # INDUCTION MANAGEMENT
            # ==========================================================
            ('ACCESS_INDUCTION', 'Access Induction','Can access induction dashboard and scorecard','INDUCTION', 'MODULE_ACCESS', 1),
            ('ACCESS_INDUCTION_QUE', 'Access Induction Questions','Can access and manage induction questions','INDUCTION', 'MODULE_ACCESS', 2),
            ('ACCESS_INDUCTION_VIDEO', 'Access Induction Videos','Can access and manage induction videos','INDUCTION', 'MODULE_ACCESS', 3),
            ('VIEW_ASSIGN_QUE', 'View Assigned Questions','Can view assigned induction questions','INDUCTION', 'VIEW', 4),
            ('ADD/EDIT_ASSIGN_QUE', 'Add/Edit Assigned Questions','Can assign and edit question assignments','INDUCTION', 'CREATE', 5),
            ('APPROVE_INDUCTION', 'Approve/Reject Induction','Can approve or reject induction requests','INDUCTION', 'APPROVE', 7),
            ('MANAGE_GATE_PASS', 'Manage Gate Pass','Can manage gate pass check-in and check-out','INDUCTION', 'UPDATE', 8),
        ]

        created = 0
        updated = 0
        
        for code, name, desc, module, perm_type, order in permissions_data:
            perm, is_created = Permissions.objects.update_or_create(
                code=code,
                defaults={
                    'name': name,
                    'description': desc,
                    'module': module,
                    'permission_type': perm_type,
                    'display_order': order
                }
            )
            if is_created:
                created += 1
                self.stdout.write(self.style.SUCCESS(f'✓ Created: {code}'))
            else:
                updated += 1
                self.stdout.write(self.style.WARNING(f'⟳ Updated: {code}'))
        
        self.stdout.write(self.style.SUCCESS(f'\n✓ Created: {created}'))
        self.stdout.write(self.style.WARNING(f'⟳ Updated: {updated}'))
        self.stdout.write(self.style.SUCCESS(f'━ Total: {created + updated}\n'))